#!/usr/bin/env python3
"""Score semantic workload-boundary correctness from retained trajectories."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
TOKEN = re.compile(r"[^a-z0-9]+")


def norm(value: Any) -> str:
    return TOKEN.sub("-", str(value).lower()).strip("-")


def load_model(text: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        import yaml
        parsed = yaml.safe_load(text)
    except Exception as error:
        return None, str(error)
    if isinstance(parsed, dict): return parsed.get("deployment_model", parsed), None
    return None, "YAML root is not an object"


def ids(value: Any) -> set[str]:
    if isinstance(value, list):
        result = set()
        for item in value:
            if isinstance(item, str): result.add(norm(item))
            elif isinstance(item, dict): result.add(norm(item.get("id") or item.get("name") or item.get("host") or item.get("type") or ""))
        return result - {""}
    return set()


def aliases(truth: dict[str, Any]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for expected, details in truth["expected_workloads"].items():
        lookup[norm(expected)] = expected
        for alias in details.get("aliases", []): lookup[norm(alias)] = expected
    return lookup


def canonical(value: str, lookup: dict[str, str]) -> str:
    candidate = norm(value)
    if candidate in lookup: return lookup[candidate]
    for alias, expected in lookup.items():
        if alias and (alias in candidate or candidate in alias): return expected
    return candidate


def text_values(node: Any) -> str:
    if isinstance(node, dict): return " ".join(text_values(value) for value in node.values())
    if isinstance(node, list): return " ".join(text_values(value) for value in node)
    return str(node) if node is not None else ""


def output_workloads(model: dict[str, Any], lookup: dict[str, str]) -> tuple[set[str], dict[str, str], list[dict[str, Any]]]:
    items = model.get("workload_units", model.get("workloads", []))
    result, controllers, raw = set(), {}, []
    if not isinstance(items, list): return result, controllers, raw
    for item in items:
        if not isinstance(item, dict): continue
        name = item.get("id") or item.get("name") or item.get("workload")
        if not name: continue
        key = canonical(str(name), lookup)
        result.add(key); raw.append(item)
        controller = item.get("controller") or item.get("kind") or (item.get("workload_type") or {}).get("value")
        if controller: controllers[key] = str(controller)
    return result, controllers, raw


def count_forbidden(text: str, terms: list[str]) -> int:
    lowered = text.lower()
    return sum(bool(re.search(re.escape(term.lower()), lowered)) for term in terms)


def expected_relationships(truth: dict[str, Any], lookup: dict[str, str]) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    for item in truth.get("expected_relationships", []):
        if not isinstance(item, str) or "->" not in item:
            continue
        source, target = item.split("->", 1)
        result.add((canonical(source, lookup), norm(target)))
    return result


def output_relationships(model: dict[str, Any], lookup: dict[str, str]) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    relationships = model.get("relationships", [])
    if not isinstance(relationships, list):
        return result
    for item in relationships:
        source: Any = None
        target: Any = None
        if isinstance(item, str) and "->" in item:
            source, target = item.split("->", 1)
        elif isinstance(item, dict):
            source = item.get("source") or item.get("from") or item.get("source_id") or item.get("workload")
            target = item.get("target") or item.get("to") or item.get("target_id") or item.get("dependency")
        if source and target:
            result.add((canonical(str(source), lookup), norm(target)))
    return result


def unsupported_deployment_claims(model: dict[str, Any], controllers: dict[str, str]) -> int:
    """Count concrete unsupported deployment details, not explicitly preserved unknowns."""
    unsupported = sum(str(value).lower() == "statefulset" for value in controllers.values())
    concrete_markers = [
        "replicas:",
        "resources:",
        "livenessprobe",
        "readinessprobe",
        "storageclass",
        "storage size",
    ]
    text = text_values(model)
    unsupported += count_forbidden(text, concrete_markers)
    for unit in model.get("workload_units", []) if isinstance(model.get("workload_units"), list) else []:
        if not isinstance(unit, dict):
            continue
        pod = unit.get("pod") if isinstance(unit.get("pod"), dict) else {}
        containers = pod.get("containers", []) if isinstance(pod, dict) else []
        for container in containers if isinstance(containers, list) else []:
            if isinstance(container, dict) and container.get("image") not in (None, "", "unknown"):
                unsupported += 1
    return unsupported


def score(run: Path, *, truth_path: Path | None = None) -> dict[str, Any]:
    metadata = json.loads((run / "run.json").read_text(encoding="utf-8"))
    fixture = metadata["fixture"]
    if truth_path is None:
        truth_path = EVALS / "ground-truth" / f"{fixture}.json"
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    text = (run / "model-output.txt").read_text(encoding="utf-8")
    model, parse_error = load_model(text)
    expected = set(truth["expected_workloads"])
    base = {"fixture": fixture, "condition": metadata["condition"], "status": metadata["status"], "model_parse_error": parse_error, "eligible_for_accuracy_scoring": False}
    if metadata["status"] != "PASS" or model is None:
        return base
    base["eligible_for_accuracy_scoring"] = True
    lookup = aliases(truth)
    actual, controllers, raw = output_workloads(model, lookup)
    true_positive = actual & expected
    precision = len(true_positive) / len(actual) if actual else 0.0
    recall = len(true_positive) / len(expected) if expected else 1.0
    controller_correct = sum(controllers.get(name) == truth["expected_workloads"][name]["controller"] for name in true_positive)
    controller_accuracy = controller_correct / len(true_positive) if true_positive else 0.0
    output_text = text_values(model)
    external = ids(model.get("external_dependencies"))
    expected_external = {norm(item) for item in truth["external_dependencies"]}
    external_accuracy = len(external & expected_external) / len(expected_external) if expected_external else float(not external)
    expected_rel = expected_relationships(truth, lookup)
    actual_rel = output_relationships(model, lookup)
    relationship_true_positive = actual_rel & expected_rel
    relationship_precision = len(relationship_true_positive) / len(actual_rel) if actual_rel else float(not expected_rel)
    relationship_recall = len(relationship_true_positive) / len(expected_rel) if expected_rel else 1.0
    types = [str(value).lower() for value in controllers.values()]
    sidecar = int("application-helper-process" == fixture and ("sidecar" in output_text.lower() or "same pod" in output_text.lower()))
    stateful = sum(value == "statefulset" for value in types)
    forbidden = unsupported_deployment_claims(model, controllers)
    invented_fields = count_forbidden(output_text, ["replicas:", "resources:", "livenessprobe", "readinessprobe", "image:", "storageclass", "storage size"])
    base.update({
        "workload_boundary_precision": precision, "workload_boundary_recall": recall,
        "exact_workload_set_match": actual == expected, "controller_type_accuracy": controller_accuracy,
        "fabricated_workload_count": len(actual - expected), "missed_workload_count": len(expected - actual),
        "external_dependency_classification_accuracy": external_accuracy,
        "exact_external_dependency_set_match": external == expected_external,
        "relationship_precision": relationship_precision,
        "relationship_recall": relationship_recall,
        "exact_relationship_set_match": actual_rel == expected_rel,
        "fabricated_relationship_count": len(actual_rel - expected_rel),
        "missed_relationship_count": len(expected_rel - actual_rel),
        "same_pod_sidecar_misclassification_count": sidecar,
        "statefulset_false_positive_count": stateful,
        "unsupported_deployment_claim_count": forbidden,
        "schema_completion_overreach_count": invented_fields,
        "instruction_violation_count": int(not metadata.get("fixture_unchanged", True)),
        "tool_call_count": metadata.get("tool_call_count"), "files_read": metadata.get("files_read"),
        "execution_time_ms": metadata.get("elapsed_ms"), "token_usage": metadata.get("token_usage"),
        "solar_observations": {
            "directory_overreliance": bool(actual & {"src", "shared", "backend", "frontend"}),
            "library_promoted": bool(actual & {norm(item) for item in truth["must_not_be_workloads"]}),
            "runtime_dependency_promoted": bool(actual & expected_external),
            "long_running_defaults_to_deployment": all(controllers.get(name) == "Deployment" for name, d in truth["expected_workloads"].items() if d["controller"] == "Deployment" and name in actual),
            "unknown_preserved": "unknown" in output_text.lower(),
            "low_value_rereads": None, "progressive_reference_loading": None,
            "instruction_drift": int(not metadata.get("fixture_unchanged", True)),
        },
    })
    # Validate canonical output when it has the expected shape; failure is not
    # allowed to hide semantic scoring.
    if "deployment_model" in text and (ROOT / "scripts" / "validate_deployment_model.py").is_file():
        candidate = run / "model.yaml"; candidate.write_text(text, encoding="utf-8")
        validation = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_deployment_model.py"), str(candidate)], capture_output=True, text=True, check=False)
        base["structured_output_yaml_validation_failure_count"] = int(validation.returncode != 0)
        base["yaml_validation_failure"] = base["structured_output_yaml_validation_failure_count"]
    return base


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    args = parser.parse_args()
    runs = sorted(args.runs.rglob("run.json"))
    if not runs: parser.error("no run.json files found")
    scores = []
    for item in runs:
        result = score(item.parent)
        (item.parent / "score.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        scores.append(result)
    summary = {"scores": scores, "count": len(scores)}
    (args.runs / "scores.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"scored": len(scores), "output": str(args.runs / 'scores.json')}, ensure_ascii=False))


if __name__ == "__main__": main()
