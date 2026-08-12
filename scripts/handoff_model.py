"""Build the evidence-grounded Kubernetes Deployment Handoff Model v0.1.

This module deliberately does not decide workload boundaries. Callers provide
the existing boundary/controller reasoning as ``workload_decisions``; this
module keeps observed facts, derived conclusions, and unresolved decisions
separate in the emitted document.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any
from urllib.parse import urlsplit


SCHEMA_VERSION = "kubernetes_deployment_handoff/v0.1"
UNKNOWN = {"layer": "unresolved", "status": "unknown", "evidence": []}


def _evidence(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Use small, traceable references instead of copying facts into conclusions."""
    return [{"kind": fact["kind"], "sources": fact.get("sources", [])} for fact in facts]


def _by_kind(facts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fact in facts:
        grouped[str(fact.get("kind"))].append(fact)
    return grouped


def _value(fact: dict[str, Any]) -> dict[str, Any]:
    value = fact.get("value")
    return value if isinstance(value, dict) else {}


def _source_in_context(source: str, context: str | None) -> bool:
    if context in (None, ".", "./"):
        return True
    prefix = context.strip("./").rstrip("/") + "/"
    return source.startswith(prefix)


def _facts_in_context(facts: list[dict[str, Any]], context: str | None) -> list[dict[str, Any]]:
    return [fact for fact in facts if any(_source_in_context(source, context) for source in fact.get("sources", []))]


def _python_target_source(target: str) -> str | None:
    """Convert a mechanically observed Python module/script target to a source path."""
    module = target.split(":", 1)[0]
    if not module or any(part in {"", ".."} for part in module.split(".")):
        return None
    return module.replace(".", "/") + ".py"


def _service_owned_sources(kind: dict[str, list[dict[str, Any]]], service: str | None) -> set[str]:
    """Return source files explicitly tied to one Compose service command."""
    if not isinstance(service, str):
        return set()
    owned: set[str] = set()
    service_commands = [fact for fact in kind["compose_service_descriptor"] if _value(fact).get("service") == service]
    command_texts = {str(_value(fact).get("command") or _value(fact).get("entrypoint")) for fact in service_commands if _value(fact).get("command") or _value(fact).get("entrypoint")}
    for fact in kind["executable_target"]:
        value = _value(fact)
        if value.get("origin") != "compose_command" or value.get("command") not in command_texts:
            continue
        source = _python_target_source(str(value.get("target", "")))
        if source:
            owned.add(source)
    return owned


def _facts_in_sources(facts: list[dict[str, Any]], sources: set[str]) -> list[dict[str, Any]]:
    return [fact for fact in facts if any(source in sources for source in fact.get("sources", []))]


def _observed(value: Any, facts: list[dict[str, Any]]) -> dict[str, Any]:
    return {"layer": "observed", "status": "observed", "value": value, "evidence": _evidence(facts)}


def _unknown(question: str) -> dict[str, Any]:
    return {**UNKNOWN, "engineer_input_required": question}


def _relationship_type(scheme: str) -> str:
    return {"http": "HTTP", "https": "HTTP", "postgres": "SQL", "postgresql": "SQL", "mysql": "SQL", "redis": "cache"}.get(scheme, "unknown")


def _service_context(kind: dict[str, list[dict[str, Any]]], service: str) -> tuple[str | None, str | None, list[dict[str, Any]]]:
    provenance = [fact for fact in kind["compose_build_provenance"] if _value(fact).get("service") == service]
    data = _value(provenance[0]) if provenance else {}
    return data.get("build_context"), data.get("dockerfile"), provenance


def _external_dependencies(kind: dict[str, list[dict[str, Any]]], workload_services: set[str]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for fact in kind["compose_build_provenance"]:
        value = _value(fact)
        service = value.get("service")
        if not isinstance(service, str) or service in workload_services or value.get("repository_local_build_context_present"):
            continue
        result.append({
            "id": service,
            "layer": "derived",
            "classification": "external_dependency",
            "rationale": "Compose declares an image without a repository-local build context.",
            "image": value.get("image_reference"),
            "state_observations": [_observed(_value(mount), [mount]) for mount in kind["compose_volume_mount"] if _value(mount).get("service") == service],
            "evidence": _evidence([fact]),
        })
    known_ids = {item["id"] for item in result} | workload_services
    for fact in kind["endpoint_reference"]:
        value = _value(fact)
        try:
            hostname = urlsplit(str(value.get("endpoint", ""))).hostname
        except ValueError:
            hostname = None
        if not hostname or hostname in known_ids or hostname in {"localhost", "127.0.0.1", "::1"}:
            continue
        result.append({
            "id": hostname,
            "layer": "derived",
            "classification": "external_dependency",
            "rationale": "A literal endpoint hostname does not match a repository-owned workload service.",
            "protocol": value.get("scheme", "unknown"),
            "evidence": _evidence([fact]),
        })
        known_ids.add(hostname)
    return result


def build_handoff(repository: str, facts: list[dict[str, Any]], workload_decisions: list[dict[str, Any]]) -> dict[str, Any]:
    """Construct v0.1 handoff IR from observed facts and boundary decisions.

    ``workload_decisions`` is intentionally explicit: it is the pre-existing
    workload/controller reasoning layer, not a hidden inference by the fact
    extractor. Each item requires ``id``, ``identity``, and ``controller``.
    """
    kind = _by_kind(facts)
    workloads: list[dict[str, Any]] = []
    service_by_workload: dict[str, str] = {}
    for decision in workload_decisions:
        identity = dict(decision.get("identity") or {})
        service = identity.get("compose_service")
        if isinstance(service, str):
            service_by_workload[str(decision["id"])] = service
    workload_services = set(service_by_workload.values())
    external = _external_dependencies(kind, workload_services)
    external_ids = {item["id"] for item in external}

    for decision in workload_decisions:
        workload_id = str(decision["id"])
        identity = dict(decision.get("identity") or {})
        service = identity.get("compose_service")
        context, dockerfile, build_facts = _service_context(kind, service) if isinstance(service, str) else (None, None, [])
        scoped = _facts_in_context(facts, context or identity.get("source_prefix"))
        owned_sources = _service_owned_sources(kind, service)
        owned_scoped = _facts_in_sources(scoped, owned_sources)
        service_commands = [fact for fact in kind["compose_service_descriptor"] if _value(fact).get("service") == service and (_value(fact).get("command") or _value(fact).get("entrypoint"))]
        commands = [fact for fact in kind["dockerfile_runtime_command"] if dockerfile and _value(fact).get("dockerfile") == dockerfile]
        if not commands and service_commands:
            commands = service_commands
        if not commands:
            commands = [fact for fact in owned_scoped if fact.get("kind") == "python_launch_guard" and _value(fact).get("launch")]
        command_field = _observed(_value(commands[0]).get("command") or _value(commands[0]).get("entrypoint") or _value(commands[0]).get("launch"), commands) if commands else _unknown("determine the production container command")
        ownership_field = {
            "layer": "observed",
            "status": "observed",
            "value": "repository_local_build_context",
            "evidence": _evidence(build_facts),
        } if context else _unknown("determine whether the service is repository-owned or external")
        if not context and build_facts and any(fact.get("kind") == "repository_service_ownership" and _value(fact).get("service") == service for fact in facts):
            ownership_field = {
                "layer": "unresolved",
                "status": "ambiguous",
                "reason": "The service is marked repository-owned but has no repository-local build context.",
                "evidence": _evidence(build_facts + [fact for fact in facts if fact.get("kind") == "repository_service_ownership" and _value(fact).get("service") == service]),
            }
        runtime = {
            "command": command_field,
            "args": _unknown("determine command arguments when the runtime definition is shell-form or absent"),
            "working_directory": _unknown("determine the runtime working directory"),
            "build_context": _observed(context, build_facts) if context else _unknown("determine the build context"),
            "dockerfile": _observed(dockerfile, build_facts) if dockerfile else _unknown("determine the Dockerfile"),
            "ownership": ownership_field,
        }
        controller = dict(decision.get("controller") or {})
        controller_sources = [str(source) for source in controller.get("evidence_sources", [])]
        controller_entry = {
            "layer": "derived",
            "recommendation": controller.get("recommendation", "unknown"),
            "confidence": controller.get("confidence", "low"),
            "rationale": controller.get("rationale", "No controller rationale was supplied."),
            "evidence": [{"kind": "analysis_decision_support", "sources": controller_sources}] if controller_sources else [],
        }
        inbound = [fact for fact in kind["compose_network_binding"] if _value(fact).get("service") == service]
        inbound += [fact for fact in kind["dockerfile_exposed_port"] if dockerfile and _value(fact).get("dockerfile") == dockerfile]
        config = [fact for fact in kind["compose_environment"] if _value(fact).get("service") == service]
        config += [fact for fact in owned_scoped if fact.get("kind") in {"dockerfile_environment", "environment_read"}]
        state = [fact for fact in kind["compose_volume_mount"] if _value(fact).get("service") == service]
        state += [fact for fact in owned_scoped if fact.get("kind") == "filesystem_write"]
        health = [fact for fact in owned_scoped if fact.get("kind") in {"dockerfile_healthcheck", "health_route"}]
        image_facts = [fact for fact in kind["compose_build_provenance"] if _value(fact).get("service") == service and _value(fact).get("image_reference")]
        unresolved = ["replica count", "CPU and memory requests/limits", "production image reference", "health probe support and endpoint"]
        workloads.append({
            "id": workload_id,
            "identity": {"layer": "derived", "value": identity, "evidence": _evidence(build_facts)},
            "runtime": {**runtime, "image": _observed(_value(image_facts[0]).get("image_reference"), image_facts) if image_facts else _unknown("provide the production image reference")},
            "lifecycle": {"layer": "derived", "mode": decision.get("lifecycle", "unknown"), "evidence": _evidence([fact for fact in kind["scheduled_or_finite_execution_signal"] if any(source in fact.get("sources", []) for source in controller_sources)])},
            "controller": controller_entry,
            "network": {"inbound": [_observed(_value(fact), [fact]) for fact in inbound], "service_decision": _unknown("determine whether consumers require a Kubernetes Service")},
            "configuration": {
                "environment": [_observed(_value(fact), [fact]) for fact in config],
                "config_candidates": [item for item in [_value(fact) for fact in config] if item.get("value_classification") == "configuration_candidate"],
                "secret_candidates": [item for item in [_value(fact) for fact in config] if item.get("value_classification") == "secret_candidate"],
            },
            "state": {"observed": [_observed(_value(fact), [fact]) for fact in state], "persistent_storage": _unknown("determine which observed paths must survive pod replacement")},
            "health": {"evidence": [_observed(_value(fact), [fact]) for fact in health], "readiness_candidates": [], "liveness_candidates": [], "status": "observed" if health else "unknown"},
            "unresolved": unresolved,
        })

    relationships: list[dict[str, Any]] = []
    for fact in kind["compose_dependency"]:
        value = _value(fact)
        source = next((wid for wid, service in service_by_workload.items() if service == value.get("source")), None)
        target_service = value.get("target")
        if source and isinstance(target_service, str):
            target_workload = next((wid for wid, service in service_by_workload.items() if service == target_service), None)
            relationships.append({"layer": "observed", "source": source, "target": {"id": target_workload or target_service, "kind": "workload" if target_workload else "external_dependency" if target_service in external_ids else "unknown"}, "relationship_type": value.get("relationship_type", "unknown"), "protocol": "unknown", "endpoint_source": "compose depends_on", "evidence": _evidence([fact])})
    for workload_id, service in service_by_workload.items():
        context, _, _ = _service_context(kind, service)
        endpoint_scope = _facts_in_sources(kind["endpoint_reference"], _service_owned_sources(kind, service)) or _facts_in_context(kind["endpoint_reference"], context)
        for fact in endpoint_scope:
            value = _value(fact)
            try:
                target = urlsplit(value["endpoint"]).hostname
            except (KeyError, ValueError):
                target = None
            if not target or target not in external_ids | workload_services:
                continue
            target_workload = next((wid for wid, item_service in service_by_workload.items() if item_service == target), None)
            relationships.append({"layer": "observed", "source": workload_id, "target": {"id": target_workload or target, "kind": "workload" if target_workload else "external_dependency"}, "relationship_type": _relationship_type(value.get("scheme", "")), "protocol": value.get("scheme", "unknown"), "endpoint_source": value["endpoint"], "evidence": _evidence([fact])})
    unique_relationships = list({(item["source"], item["target"]["id"], item["protocol"], item["endpoint_source"]): item for item in relationships}.values())
    return {
        "schema_version": SCHEMA_VERSION,
        "repository": {"id": repository},
        "workloads": workloads,
        "external_dependencies": external,
        "relationships": unique_relationships,
        "engineer_input_required": ["replica count", "CPU and memory requests/limits", "production hostname or ingress policy", "production secret values"],
    }


def validate_handoff(handoff: dict[str, Any]) -> list[str]:
    """Return deterministic structural errors without interpreting the model."""
    errors: list[str] = []
    if handoff.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version is missing or unsupported")
    for key in ("repository", "workloads", "external_dependencies", "relationships", "engineer_input_required"):
        if key not in handoff:
            errors.append(f"missing top-level field: {key}")
    workloads = handoff.get("workloads", [])
    if not isinstance(workloads, list):
        return [*errors, "workloads must be a list"]
    for workload in workloads:
        identifier = workload.get("id", "<unknown>")
        command = workload.get("runtime", {}).get("command", {})
        if command.get("status") not in {"observed", "unknown"}:
            errors.append(f"{identifier}: runtime command must be observed or unknown")
        controller = workload.get("controller", {})
        if controller.get("layer") != "derived" or not controller.get("rationale") or not isinstance(controller.get("evidence"), list):
            errors.append(f"{identifier}: derived controller requires rationale and evidence list")
        if not isinstance(workload.get("unresolved"), list):
            errors.append(f"{identifier}: unresolved must be a list")
    for relationship in handoff.get("relationships", []):
        if not all(key in relationship for key in ("source", "target", "relationship_type", "protocol", "endpoint_source", "evidence")):
            errors.append("relationship is missing a required structured field")
    return errors
