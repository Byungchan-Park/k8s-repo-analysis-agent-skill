# Kubernetes Deployment Handoff Model v0.1 Report

## Classification

`HANDOFF_MODEL_V0_1_READY`

## 1. Product definition

The handoff provides a downstream Kubernetes engineer or agent with normalized runtime, controller, build, network, relationship, configuration, state, health, provenance, and unresolved-decision context. It is an analysis IR, not Kubernetes manifest YAML.

## 2. Schema

`handoff_model_v0_1` contains `repository`, `workloads`, `external_dependencies`, `relationships`, and global `engineer_input_required`. Workload fields are `identity`, `runtime`, `lifecycle`, `controller`, `network`, `configuration`, `state`, `health`, and `unresolved`. Material values carry `layer` (`observed`, `derived`, or `unresolved`), `status` where applicable, and evidence with repository-relative sources.

## 3. Evidence mapping

| Handoff field | Evidence fact(s) | Reasoning |
|---|---|---|
| runtime command/build | `dockerfile_runtime_command`, `python_launch_guard`, `compose_build_provenance` | Observed; unknown when no command/image is present. |
| lifecycle/controller | `scheduled_or_finite_execution_signal` plus separately supplied current workload reasoning | Derived recommendation includes rationale and sources. |
| inbound network | `compose_network_binding`, `dockerfile_exposed_port` | Observed port binding/exposure; Service remains an engineer decision. |
| relationships | `compose_dependency`, `endpoint_reference` | Observed source/target/protocol records; target ownership is derived from supplied workload decisions. |
| config/secrets | `compose_environment`, `dockerfile_environment`, `environment_read`, `runtime_configuration` | Names are candidates only; endpoint credentials are redacted. |
| state | `compose_volume_mount`, `filesystem_write` | Observed paths/mounts; persistence remains unknown. |
| health | `dockerfile_healthcheck`, `health_route` | Observed candidates only; no probe path is invented. |

## 4. Gap analysis

| Capability | Already observed? | Structured? | Provenance retained? | Downstream usefulness | Missing work |
|---|---|---|---|---|---|
| Build/runtime | yes | yes | yes | high | none for v0.1 |
| Ports/Compose dependency | partly | yes | yes | high | generic Compose parsing added |
| Endpoint/config/secret candidates | partly | yes | yes | high | literal URL/env parsing added |
| State/health | partly | yes | yes | medium | literal mounts/writes/health signals added |
| Workload boundary/controller | yes | supplied separately | yes | high | preserve current reasoning; do not put conclusions in extractor |

## 5. Real-repository examples

Generated JSON examples: `artifacts/runs/handoff-model-v0.1/20260812T084404Z/examples/repo-01.json` through `repo-04.json`. They are based only on the frozen D19 snapshots; no ground truth or snapshot was modified.

## 6. Sufficiency matrix

| Repo | Runtime | Relationships | Network | Config/Secrets | State | Health | Controller Context | Engineer Follow-up |
|---|---|---|---|---|---|---|---|---|
| repo-01 | partially_available | unavailable_from_repository | unavailable_from_repository | unavailable_from_repository | unavailable_from_repository | unavailable_from_repository | available | available |
| repo-02 | available | available | available | available | available | unavailable_from_repository | available | available |
| repo-03 | available | unavailable_from_repository | available | unavailable_from_repository | unavailable_from_repository | unavailable_from_repository | available | available |
| repo-04 | available | available | available | available | unavailable_from_repository | unavailable_from_repository | available | available |

## 7. Regression results

- `python scripts/test_d19_process_evidence_extractor.py`: 6 tests pass, including new generic Compose/environment/network/state/endpoint evidence coverage.
- `python scripts/test_handoff_model.py`: 3 tests pass for controller provenance, structured relationship edges, external dependencies, explicit unknowns, and structural validation.
- `python scripts/test_handoff_model_v01_evaluation.py`: 1 test passes for all four examples and coverage categories.
- Generated example structural validation: all four result arrays are empty.
- Existing `python scripts/test_d21_qwen_provider_config.py` and `python scripts/run_d21_r_topology_regression.py --verify-only` remain the topology regression controls; no live model run was started.

## 8. Known limitations

- The current topology baseline still has the repo-04 Flower ownership limitation (D21-R: 6/8 semantic topology/controller, two fabricated Flower workloads). This v0.1 work documents it and does not add a Flower-specific rule.
- Repository evidence usually cannot determine replica count, resources, production image tag, secrets, ingress policy, persistence requirement, or probe timings. These stay unresolved.
- Health is unavailable_from_repository in all four frozen examples; v0.1 therefore supplies no fabricated probe.

## 9. Next recommended capability

The largest measured gap is health evidence, which is unavailable from these snapshots rather than an extractor failure. The next capability should be deeper relationship/configuration coverage (especially configuration-file endpoint discovery and typed `depends_on` conditions), because it can improve manifest drafting where evidence exists without prematurely expanding controller scope.
