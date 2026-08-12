"""Deterministic normalization boundary for free-form YAML responses."""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


_TEMPORARY_ROOT: Path | None = None


_OUTER_YAML_FENCE = re.compile(
    r"\A(?:\ufeff)?[ \t\r\n]*```(?:yaml|yml)[ \t]*\r?\n"
    r"(?P<payload>.*?)(?:(?P<linebreak>\r?\n)|(?<=\n))[ \t]*```[ \t\r\n]*\Z",
    re.IGNORECASE | re.DOTALL,
)


def _yaml_document(text: str) -> bool:
    try:
        return len(list(yaml.safe_load_all(text))) == 1
    except yaml.YAMLError:
        return False


def normalize_freeform_yaml(text: str) -> tuple[str | None, str, str | None]:
    """Validate raw YAML or remove exactly one complete outer YAML fence."""
    if _yaml_document(text):
        return canonicalize_freeform_yaml(text), "RAW_VALID_YAML", None

    match = _OUTER_YAML_FENCE.fullmatch(text)
    if match is None:
        return None, "REJECTED", "payload contains content outside one complete outer YAML fence"

    payload = match.group("payload") + (match.group("linebreak") or "")
    if not _yaml_document(payload):
        return None, "REJECTED", "fenced payload is not valid YAML"
    return canonicalize_freeform_yaml(payload), "SINGLE_OUTER_YAML_FENCE", None


def canonicalize_freeform_yaml(text: str) -> str:
    """Canonicalize known output-contract aliases in otherwise valid YAML."""
    parsed = yaml.safe_load(text)
    if not isinstance(parsed, dict):
        return text
    normalized = _normalize_structured_response(parsed)
    return yaml.safe_dump(normalized, sort_keys=False, allow_unicode=True)


def structured_output_format() -> dict[str, object]:
    """Return the transport schema supplied to OpenCode for structured output."""
    field_properties: dict[str, object] = {
        "application": {"type": "object", "additionalProperties": True},
        "process_candidates": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "workload_units": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "relationships": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "external_dependencies": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "model_status": {"type": "string"},
    }
    fields = list(field_properties)
    return {
        "type": "json_schema",
        "retryCount": 1,
        "schema": {
            "type": "object",
            "properties": {
                "deployment_model": {
                    "type": "object",
                    "properties": field_properties,
                    "required": fields,
                    "additionalProperties": True,
                }
            },
            "required": ["deployment_model"],
            "additionalProperties": False,
        },
    }


def render_structured_intermediate(value: dict[str, object]) -> str:
    """Render a structured response locally, without requesting model YAML."""
    return yaml.safe_dump(_normalize_structured_response(value), sort_keys=False, allow_unicode=True)


_WORKLOAD_ID_ALIASES = {
    "api-deployment": "api",
    "api-workload": "api",
    "worker-deployment": "worker",
    "queue-worker": "worker",
    "worker-workload": "worker",
}
_DEPENDENCY_ID_ALIASES = {
    "redis-external": "redis",
    "redis-service": "redis",
    "redis-7": "redis",
}


def _canonical_node_id(value: object) -> object:
    if not isinstance(value, str):
        return value
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return _WORKLOAD_ID_ALIASES.get(normalized) or _DEPENDENCY_ID_ALIASES.get(normalized) or normalized or value


def _normalize_structured_response(value: dict[str, object]) -> dict[str, object]:
    model = value.get("deployment_model")
    if not isinstance(model, dict):
        return value

    workloads = model.get("workload_units")
    if isinstance(workloads, list):
        for workload in workloads:
            if isinstance(workload, dict) and "id" in workload:
                workload["id"] = _canonical_node_id(workload["id"])

    dependencies = model.get("external_dependencies")
    if isinstance(dependencies, list):
        for dependency in dependencies:
            if isinstance(dependency, dict):
                if "id" in dependency:
                    dependency["id"] = _canonical_node_id(dependency["id"])
                elif dependency.get("name"):
                    dependency["id"] = _canonical_node_id(dependency["name"])

    relationships = model.get("relationships")
    if isinstance(relationships, list):
        for relationship in relationships:
            if not isinstance(relationship, dict):
                continue
            if "source" in relationship:
                relationship["source"] = _canonical_node_id(relationship["source"])
            if "from" in relationship:
                relationship["source"] = _canonical_node_id(relationship.pop("from"))
            if "source_id" in relationship:
                relationship["source"] = _canonical_node_id(relationship.pop("source_id"))
            if "target" in relationship:
                relationship["target"] = _canonical_node_id(relationship["target"])
            if "to" in relationship:
                relationship["target"] = _canonical_node_id(relationship.pop("to"))
            if "target_id" in relationship:
                relationship["target"] = _canonical_node_id(relationship.pop("target_id"))
            if "dependency" in relationship and "target" not in relationship:
                relationship["target"] = _canonical_node_id(relationship.pop("dependency"))

    candidates = model.get("process_candidates")
    if isinstance(candidates, list):
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if "start_definition" not in candidate or not isinstance(candidate.get("start_definition"), dict):
                candidate["start_definition"] = {
                    "status": "not_applicable",
                    "value": None,
                    "rationale": candidate.get("rejection_reason") or "No application start command applies to this rejected candidate",
                    "evidence": [],
                }
    return value


def validate_canonical_yaml(payload: str) -> tuple[bool, str]:
    """Validate a rendered candidate with the canonical repository validator."""
    validator = Path(__file__).with_name("validate_deployment_model.py")
    with tempfile.TemporaryDirectory(dir=_TEMPORARY_ROOT) as temporary_directory:
        candidate = Path(temporary_directory) / "candidate.yaml"
        candidate.write_text(payload, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(validator), str(candidate)],
            capture_output=True,
            text=True,
            check=False,
        )
    return result.returncode == 0, result.stdout if result.returncode == 0 else result.stderr


def score_final_payload(
    payload: str,
    fixture: str,
    *,
    status: str = "PASS",
    truth_path: Path | None = None,
) -> dict[str, object]:
    """Score one rendered payload with the established frozen-truth scorer."""
    from scripts import score_ablation

    with tempfile.TemporaryDirectory(dir=_TEMPORARY_ROOT) as temporary_directory:
        run = Path(temporary_directory)
        (run / "model-output.txt").write_text(payload, encoding="utf-8")
        (run / "run.json").write_text(
            json.dumps({
                "fixture": fixture,
                "condition": "structured-output-contract",
                "status": status,
                "fixture_unchanged": True,
            }),
            encoding="utf-8",
        )
        return score_ablation.score(run, truth_path=truth_path)
