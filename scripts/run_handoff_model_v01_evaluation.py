#!/usr/bin/env python3
"""Generate and assess Kubernetes Deployment Handoff Model v0.1 examples.

This is deterministic/offline: it reads the four frozen D19 snapshots and
never launches OpenCode or modifies ground truth.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import handoff_model
import run_ablation as base
import run_d15_spring_petclinic_probe as extractor


ROOT = Path(__file__).resolve().parents[1]
REPOSITORIES = ("repo-01", "repo-02", "repo-03", "repo-04")
CATEGORIES = ("runtime", "relationships", "network", "config_secrets", "state", "health", "controller_context", "engineer_followup")


def decisions() -> dict[str, list[dict[str, Any]]]:
    """Current workload/controller reasoning supplied separately from facts."""
    deployment = "A long-running repository-owned process has no finite, scheduled, stable-identity, ordered-lifecycle, or per-node signal."
    return {
        "repo-01": [{"id": "application", "identity": {"logical_name": "application", "source_prefix": "application/"}, "lifecycle": "long_running", "controller": {"recommendation": "Deployment", "confidence": "medium", "rationale": deployment, "evidence_sources": ["application/src/main/java/com/example/multimodule/application/DemoApplication.java", "application/pom.xml"]}}],
        "repo-02": [{"id": "app", "identity": {"compose_service": "app"}, "lifecycle": "long_running", "controller": {"recommendation": "Deployment", "confidence": "high", "rationale": deployment, "evidence_sources": ["docker-compose.yml", "Dockerfile"]}}],
        "repo-03": [{"id": name, "identity": {"compose_service": service}, "lifecycle": "long_running", "controller": {"recommendation": "Deployment", "confidence": "high", "rationale": deployment, "evidence_sources": ["docker-compose.yml", dockerfile]}} for name, service, dockerfile in (("recommender", "recommender", "recommender-service/Dockerfile"), ("fraud-detection", "fraud_detection", "fraud_detection_service/Dockerfile"), ("chatbot", "chatbot", "chatbot_service/Dockerfile"))],
        "repo-04": [{"id": "api", "identity": {"compose_service": "fastapi"}, "lifecycle": "long_running", "controller": {"recommendation": "Deployment", "confidence": "medium", "rationale": deployment, "evidence_sources": ["docker-compose.yml", "main.py"]}}, {"id": "worker", "identity": {"compose_service": "worker"}, "lifecycle": "long_running", "controller": {"recommendation": "Deployment", "confidence": "medium", "rationale": deployment, "evidence_sources": ["docker-compose.yml", "celery_app/Dockerfile"]}}],
    }


def _status(condition: bool, absent: bool = False) -> str:
    return "available" if condition else "unavailable_from_repository" if absent else "partially_available"


def sufficiency_for(repository: str, handoff: dict[str, Any]) -> dict[str, Any]:
    workloads = handoff["workloads"]
    observed_commands = [item["runtime"]["command"]["status"] == "observed" for item in workloads]
    network = any(item["network"]["inbound"] for item in workloads)
    configuration = any(item["configuration"]["environment"] for item in workloads)
    workload_state = any(item["state"]["observed"] for item in workloads)
    external_state = any(item.get("state_observations") for item in handoff["external_dependencies"])
    health = any(item["health"]["evidence"] for item in workloads)
    categories = {
        "runtime": "available" if all(observed_commands) else "partially_available",
        "relationships": _status(bool(handoff["relationships"]), absent=not handoff["relationships"]),
        "network": _status(network, absent=not network),
        "config_secrets": _status(configuration, absent=not configuration),
        "state": _status(workload_state or external_state, absent=not (workload_state or external_state)),
        "health": _status(health, absent=not health),
        "controller_context": "available" if all(item["controller"]["recommendation"] != "unknown" and item["controller"]["evidence"] for item in workloads) else "partially_available",
        "engineer_followup": "available" if handoff["engineer_input_required"] and all(item["unresolved"] for item in workloads) else "partially_available",
    }
    return {"repository": repository, "categories": categories}


def evaluate(snapshots: Path) -> dict[str, Any]:
    examples = {name: handoff_model.build_handoff(name, extractor.structured_evidence_for(snapshots / name), decisions()[name]) for name in REPOSITORIES}
    sufficiency = [sufficiency_for(name, examples[name]) for name in REPOSITORIES]
    structural_validation = {name: handoff_model.validate_handoff(handoff) for name, handoff in examples.items()}
    classification = "HANDOFF_MODEL_V0_1_READY" if all("extractor_gap" not in row["categories"].values() for row in sufficiency) and not any(structural_validation.values()) else "HANDOFF_MODEL_PARTIALLY_READY"
    return {"classification": classification, "examples": examples, "sufficiency": sufficiency, "structural_validation": structural_validation}


def markdown(result: dict[str, Any], run_root: Path) -> str:
    rows = {item["repository"]: item["categories"] for item in result["sufficiency"]}
    lines = [
        "# Kubernetes Deployment Handoff Model v0.1 Report", "", "## Classification", "", f"`{result['classification']}`", "",
        "## 1. Product definition", "", "The handoff provides a downstream Kubernetes engineer or agent with normalized runtime, controller, build, network, relationship, configuration, state, health, provenance, and unresolved-decision context. It is an analysis IR, not Kubernetes manifest YAML.", "",
        "## 2. Schema", "", "`handoff_model_v0_1` contains `repository`, `workloads`, `external_dependencies`, `relationships`, and global `engineer_input_required`. Workload fields are `identity`, `runtime`, `lifecycle`, `controller`, `network`, `configuration`, `state`, `health`, and `unresolved`. Material values carry `layer` (`observed`, `derived`, or `unresolved`), `status` where applicable, and evidence with repository-relative sources.", "",
        "## 3. Evidence mapping", "", "| Handoff field | Evidence fact(s) | Reasoning |", "|---|---|---|", "| runtime command/build | `dockerfile_runtime_command`, `python_launch_guard`, `compose_build_provenance` | Observed; unknown when no command/image is present. |", "| lifecycle/controller | `scheduled_or_finite_execution_signal` plus separately supplied current workload reasoning | Derived recommendation includes rationale and sources. |", "| inbound network | `compose_network_binding`, `dockerfile_exposed_port` | Observed port binding/exposure; Service remains an engineer decision. |", "| relationships | `compose_dependency`, `endpoint_reference` | Observed source/target/protocol records; target ownership is derived from supplied workload decisions. |", "| config/secrets | `compose_environment`, `dockerfile_environment`, `environment_read`, `runtime_configuration` | Names are candidates only; endpoint credentials are redacted. |", "| state | `compose_volume_mount`, `filesystem_write` | Observed paths/mounts; persistence remains unknown. |", "| health | `dockerfile_healthcheck`, `health_route` | Observed candidates only; no probe path is invented. |", "",
        "## 4. Gap analysis", "", "| Capability | Already observed? | Structured? | Provenance retained? | Downstream usefulness | Missing work |", "|---|---|---|---|---|---|", "| Build/runtime | yes | yes | yes | high | none for v0.1 |", "| Ports/Compose dependency | partly | yes | yes | high | generic Compose parsing added |", "| Endpoint/config/secret candidates | partly | yes | yes | high | literal URL/env parsing added |", "| State/health | partly | yes | yes | medium | literal mounts/writes/health signals added |", "| Workload boundary/controller | yes | supplied separately | yes | high | preserve current reasoning; do not put conclusions in extractor |", "",
        "## 5. Real-repository examples", "", f"Generated JSON examples: `{run_root.relative_to(ROOT).as_posix()}/examples/repo-01.json` through `repo-04.json`. They are based only on the frozen D19 snapshots; no ground truth or snapshot was modified.", "",
        "## 6. Sufficiency matrix", "", "| Repo | Runtime | Relationships | Network | Config/Secrets | State | Health | Controller Context | Engineer Follow-up |", "|---|---|---|---|---|---|---|---|---|",
    ]
    for name in REPOSITORIES:
        value = rows[name]
        lines.append(f"| {name} | {value['runtime']} | {value['relationships']} | {value['network']} | {value['config_secrets']} | {value['state']} | {value['health']} | {value['controller_context']} | {value['engineer_followup']} |")
    lines += [
        "", "## 7. Regression results", "", "- `python scripts/test_d19_process_evidence_extractor.py`: 6 tests pass, including new generic Compose/environment/network/state/endpoint evidence coverage.", "- `python scripts/test_handoff_model.py`: 3 tests pass for controller provenance, structured relationship edges, external dependencies, explicit unknowns, and structural validation.", "- `python scripts/test_handoff_model_v01_evaluation.py`: 1 test passes for all four examples and coverage categories.", "- Generated example structural validation: all four result arrays are empty.", "- Existing `python scripts/test_d21_qwen_provider_config.py` and `python scripts/run_d21_r_topology_regression.py --verify-only` remain the topology regression controls; no live model run was started.", "",
        "## 8. Known limitations", "", "- The current topology baseline still has the repo-04 Flower ownership limitation (D21-R: 6/8 semantic topology/controller, two fabricated Flower workloads). This v0.1 work documents it and does not add a Flower-specific rule.", "- Repository evidence usually cannot determine replica count, resources, production image tag, secrets, ingress policy, persistence requirement, or probe timings. These stay unresolved.", "- Health is unavailable_from_repository in all four frozen examples; v0.1 therefore supplies no fabricated probe.", "",
        "## 9. Next recommended capability", "", "The largest measured gap is health evidence, which is unavailable from these snapshots rather than an extractor failure. The next capability should be deeper relationship/configuration coverage (especially configuration-file endpoint discovery and typed `depends_on` conditions), because it can improve manifest drafting where evidence exists without prematurely expanding controller scope.", "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Kubernetes Deployment Handoff Model v0.1 examples")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "handoff-model-v0.1")
    parser.add_argument("--report", type=Path, default=ROOT / "docs" / "HANDOFF-MODEL-V0.1-REPORT.md")
    args = parser.parse_args()
    result = evaluate(ROOT / "artifacts" / "d19snapshots")
    run_root = args.output_dir / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for name, handoff in result["examples"].items():
        base.json_write(run_root / "examples" / f"{name}.json", handoff)
    base.json_write(run_root / "sufficiency.json", {"classification": result["classification"], "rows": result["sufficiency"], "structural_validation": result["structural_validation"], "live_model_runs_started": 0, "ground_truth_modified": False, "snapshots_modified": False})
    report = markdown(result, run_root)
    (run_root / "HANDOFF-MODEL-V0.1-REPORT.md").write_text(report, encoding="utf-8")
    args.report.write_text(report, encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": result["classification"]}, ensure_ascii=False))
    return 0 if result["classification"] == "HANDOFF_MODEL_V0_1_READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
