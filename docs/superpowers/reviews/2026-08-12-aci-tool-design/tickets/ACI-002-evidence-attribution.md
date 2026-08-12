# ACI-002 — Preserve workload-scoped and ownership-safe evidence

**Priority:** P1  
**State:** Implemented  
**Type:** Vertical slice  
**Dependencies:** None

## User outcome

The handoff attributes runtime configuration, relationships, state, and health
evidence only to the workload they support. When ownership or source scope is
not deterministically known, the handoff says so instead of guessing.

## Evidence

`handoff_model.py` treats repository root build context (`.`) as matching every
source path. In the generated repo-04 handoff, the API workload receives
`celery_app/Dockerfile` and `celery_app/__init__.py` evidence, including Redis
relationships and environment candidates. The same builder classifies every
image-only Compose service with no local build context as an external
dependency.

Sources:

- `scripts/handoff_model.py`
- `artifacts/runs/handoff-model-v0.1/20260812T084404Z/examples/repo-04.json`

## Scope

- Attribute a fact to a workload only through an explicit service-to-build,
  Dockerfile, or source-ownership relation.
- Emit facts without a unique owner as `unassigned` or `ambiguous`.
- Record image reference and local-build availability as provenance; do not
  derive external ownership from image-only evidence alone.
- Preserve provenance references for every material field.

## Out of scope

- Inferring workload boundaries from directory layout.
- Adding repository-specific Flower, Redis, framework, or filename rules.
- Deciding whether to expose the handoff as MCP.

## Acceptance criteria

- A root-context API/worker fixture does not give worker-only facts to the API.
- A prebuilt first-party image remains ownership-unknown unless stronger
  evidence proves otherwise.
- Existing single-service and independently built multi-service fixtures retain
  their correct associations.
- No observed fact is silently discarded; it is assigned, unassigned, or
  explicitly ambiguous.

## Verification

- Add deterministic fixtures for root-context sibling processes and an
  image-only repository-owned service.
- Validate fact provenance and workload association without launching a model.
- Re-run the existing handoff-model deterministic tests after the new fixtures
  are available.
