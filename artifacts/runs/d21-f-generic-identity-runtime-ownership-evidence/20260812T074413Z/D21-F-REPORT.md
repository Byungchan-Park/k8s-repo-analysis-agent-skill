# D21-F — Generic Workload Identity and Runtime Ownership Evidence Repair

## Classification

`IDENTITY_AND_OWNERSHIP_EVIDENCE_READY`

No Solar or OpenCode invocation was started. This validation read the frozen sanitized snapshots and regenerated structured evidence only.

## Before / after

| Repo | Old gap/conflict | New observable facts | Regression? | Conclusion leakage? |
|---|---|---|---|---|
| repo-01 | No parent-to-child Maven module/artifact/bootstrap ownership chain. | Parent module declaration; root and child artifact identities; child default-jar output; DemoApplication source-to-child-artifact ownership. | No | No |
| repo-02 | No D21 identity/ownership gap; existing chain was baseline. | Existing Compose → Dockerfile → Uvicorn target chain retained; PostgreSQL now has image/local-build provenance only. | No | No |
| repo-03 | No D21 identity/ownership gap; three chains were baseline. | All three Compose → Dockerfile → main:app chains retained; each now also has build provenance. | No | No |
| repo-04 | Celery -A module was represented as executable ownership evidence; image-only services lacked explicit build-provenance absence. | FastAPI/worker local context+Dockerfile facts; Redis/Flower image/no-local-build facts; Flower documented command retained; main.celery_app is an application/configuration reference. | No | No |

## Validation

- Extractor unit tests: `python scripts/test_d19_process_evidence_extractor.py` (5 tests passed).
- Old D19-F evidence SHA-256: `4b5134a8e49a5c8f4a7844c648312c08af719002060693014e741d61a57945df`.
- New D21-F evidence SHA-256: `fa7076995abff3662a26f889a2bc91f345f36e0c389e5e7511b6b99e57a7ccb1`.
- Per-snapshot SHA-256 verification against D19-F sanitization audit:
  - repo-01: `0638ee8e99f296807a63c08c7b42689497491a78e71598bbfbae972dd3eb6ff9` — match.
  - repo-02: `55cfb337d7304b439b2313277aae9cc45d975d9c6301ef45fce3739c1835be6b` — match.
  - repo-03: `63a3bff897191f039e3f20fb9bc2e0761f435a0163ef9ad4bd5f1e8c0ad883ee` — match.
  - repo-04: `5e2ed076aa19bb05d6d523ac6ece9ebfd5b9db8df076f6fe3fee918c2e71bf93` — match.
- Exact newly introduced fact kinds: `command_application_reference`, `command_option_argument`, `compose_build_provenance`, `executable_bootstrap_ownership`, `maven_declared_module`, `maven_module_artifact`, `maven_module_output`.
- Anti-overreach scan: no forbidden conclusion field or equivalent was found in regenerated facts.

## Required regression gates

- `repo-01-module-artifact-bootstrap-chain`: pass.
- `repo-02-compose-dockerfile-executable-chain`: pass.
- `repo-03-three-independent-chains`: pass.
- `repo-04-local-and-image-provenance`: pass.
- `repo-04-celery-configuration-not-executable`: pass.
- `no-conclusion-leakage`: pass.

## Remaining ambiguity

The evidence does not determine deployment or workload conclusions. Maven's child `application` manifest omits an explicit packaging element, so the extractor records Maven's generic default `jar` with `packaging_origin=maven_default`. Compose image references remain image provenance only; they do not establish image authorship or workload ownership.
