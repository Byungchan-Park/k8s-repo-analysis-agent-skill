#!/usr/bin/env python3
"""D15: real-repository transfer probe for deterministic structured evidence.

The evaluated working tree is a fresh, read-only-in-practice copy of the
requested repository with every ``k8s`` directory omitted. The extractor
uses generic filename and content roles only; it never reads Kubernetes
manifests and never produces workload or controller conclusions. Neither
condition receives a Skill or supplemental boundary/controller rule.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d11_minimal_exploration_policy_probe as harness


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "spring-petclinic"
MODEL = "upstage/solar-pro2"
CONDITIONS = ("open-repository-analysis", "structured-evidence")
SOURCE_URL = "https://github.com/spring-projects/spring-petclinic"
PREFLIGHT_PROMPT = "This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. Return one short acknowledgement and then stop."
VALID_CONTROLLERS = {"Deployment", "StatefulSet", "Job", "CronJob", "DaemonSet", "unknown"}
FENCE = re.compile(r"\A[ \t]*```(?:yaml|yml)?[ \t]*\r?\n(?P<body>.*?)(?:\r?\n)?[ \t]*```\s*\Z", re.I | re.S)
ROOT_BUILD_FILES = frozenset({"pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "package.json", "go.mod", "pyproject.toml", "cargo.toml", "gemfile", "composer.json", "mix.exs"})
ROOT_DOC_NAMES = frozenset({"readme.md", "readme", "readme.txt"})
RUNTIME_CONFIG_PREFIXES = ("application.", "application-", "settings.", "config.")


def source_target() -> Path:
    return ROOT / "fixtures" / FIXTURE


def sanitized_target() -> Path:
    """Return an isolated copy whose contents never include a k8s directory."""
    source = source_target()
    revision = revision_for(source)[:12]
    target = ROOT / "artifacts" / "d15target" / f"{FIXTURE}-{revision}"
    if target.exists():
        if (target / "k8s").exists() or (target / ".git").exists():
            raise RuntimeError(f"unsafe existing D15 target contains excluded content: {target}")
        return target
    if not source.is_dir():
        raise FileNotFoundError(f"repository fixture is missing: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git", "k8s", "target", "build", ".gradle"))
    if (target / "k8s").exists():
        raise RuntimeError("sanitized target unexpectedly contains excluded Kubernetes manifests")
    return target


def revision_for(target: Path) -> str:
    head = target / ".git" / "HEAD"
    if not head.is_file():
        return "unknown"
    value = head.read_text(encoding="utf-8").strip()
    if value.startswith("ref: "):
        reference = target / ".git" / value[5:]
        return reference.read_text(encoding="utf-8").strip() if reference.is_file() else "unknown"
    return value


def fact(kind: str, value: Any, *sources: str) -> dict[str, Any]:
    return {"kind": kind, "value": value, "sources": list(sources)}


def allowed_files(target: Path) -> list[Path]:
    """Enumerate ordinary repository files while mechanically excluding k8s."""
    return [path for path in target.rglob("*") if path.is_file() and ".git" not in path.parts and "k8s" not in path.parts]


def inventory_for(target: Path) -> list[dict[str, str]]:
    candidates: dict[str, str] = {}

    def add(path: Path, category: str) -> None:
        if path.is_file() and "k8s" not in path.relative_to(target).parts:
            candidates.setdefault(path.relative_to(target).as_posix(), category)

    for path in target.iterdir():
        if not path.is_file():
            continue
        name = path.name.lower()
        if name in ROOT_BUILD_FILES:
            add(path, "root-build-manifest")
        elif name in ROOT_DOC_NAMES:
            add(path, "root-runtime-documentation")
        elif name.startswith(("docker-compose", "compose.")) or name in {"dockerfile", "containerfile"}:
            add(path, "container-or-process-descriptor")
    for path in allowed_files(target):
        name = path.name.lower()
        rel = path.relative_to(target).as_posix()
        if name in {"dockerfile", "containerfile"}:
            add(path, "container-or-process-descriptor")
        elif (name.endswith("application.java") or name.endswith("application.kt")) and "test" not in path.relative_to(target).parts:
            add(path, "application-bootstrap-candidate")
        elif name.startswith(RUNTIME_CONFIG_PREFIXES) and ("resources/" in rel or "/config/" in rel):
            add(path, "runtime-configuration")
    return [{"path": path, "category": candidates[path]} for path in sorted(candidates)]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _compose_files(target: Path) -> list[Path]:
    return [path for path in allowed_files(target) if path.name.lower().startswith(("docker-compose", "compose."))]


def _relative_if_local(target: Path, path: Path) -> str | None:
    try:
        return path.resolve().relative_to(target.resolve()).as_posix()
    except ValueError:
        return None


_ENDPOINT = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://(?P<authority>[^\s/'\"`]+)(?P<path>/[^\s'\"`]*)?")
_SECRET_NAME = re.compile(r"(?:password|passwd|secret|token|credential|database_url|dsn|private|api[_-]?key)", re.I)


def _value_classification(name: str) -> str:
    return "secret_candidate" if _SECRET_NAME.search(name) else "configuration_candidate"


def _endpoint_facts(text: str, origin: str, source: str) -> list[dict[str, Any]]:
    """Return literal URL-like endpoint references with credentials removed."""
    found: list[dict[str, Any]] = []
    for match in _ENDPOINT.finditer(text):
        authority = match.group("authority").rsplit("@", 1)[-1]
        endpoint = f"{match.group('scheme').lower()}://{authority}{match.group('path') or ''}"
        found.append(fact("endpoint_reference", {
            "endpoint": endpoint,
            "scheme": match.group("scheme").lower(),
            "origin": origin,
        }, source))
    return list({json.dumps(item["value"], sort_keys=True): item for item in found}.values())


def _compose_port_binding(service: str, value: Any) -> dict[str, str] | None:
    raw = str(value)
    if isinstance(value, dict):
        published, target = value.get("published"), value.get("target")
        protocol = str(value.get("protocol", "tcp"))
        if published is None or target is None:
            return None
        return {"service": service, "host_port": str(published), "container_port": str(target), "protocol": protocol}
    raw, protocol = (raw.rsplit("/", 1) + ["tcp"])[:2] if "/" in raw else (raw, "tcp")
    parts = raw.split(":")
    if len(parts) < 2:
        return None
    return {"service": service, "host_port": parts[-2], "container_port": parts[-1], "protocol": protocol}


def _compose_environment_entries(service: str, value: Any) -> list[dict[str, Any]]:
    entries: list[tuple[str, str | None]] = []
    if isinstance(value, dict):
        entries = [(str(name), str(item) if item is not None else None) for name, item in value.items()]
    elif isinstance(value, list):
        for item in value:
            if not isinstance(item, str):
                continue
            name, raw = item.split("=", 1) if "=" in item else (item, None)
            entries.append((name, raw))
    result: list[dict[str, Any]] = []
    for name, raw in entries:
        item: dict[str, Any] = {"service": service, "name": name, "value_classification": _value_classification(name)}
        if raw:
            endpoints = _endpoint_facts(raw, "compose_environment", "")
            if endpoints:
                item["endpoint"] = endpoints[0]["value"]["endpoint"]
        result.append(item)
    return result


def _compose_volume_binding(service: str, value: Any) -> dict[str, str] | None:
    if isinstance(value, dict):
        source, target = value.get("source"), value.get("target")
        if source is None or target is None:
            return None
        item = {"service": service, "source": str(source), "target": str(target)}
        if value.get("read_only") is True:
            item["mode"] = "ro"
        return item
    parts = str(value).split(":")
    if len(parts) < 2:
        return None
    item = {"service": service, "source": parts[0], "target": parts[1]}
    if len(parts) > 2 and parts[2]:
        item["mode"] = parts[2]
    return item


def _compose_service_facts(target: Path) -> tuple[list[dict[str, Any]], set[str]]:
    """Return observable Compose fields and repository-local Dockerfile links."""
    facts: list[dict[str, Any]] = []
    dockerfiles: set[str] = set()
    for compose_path in _compose_files(target):
        relative = compose_path.relative_to(target).as_posix()
        try:
            document = yaml.safe_load(_text(compose_path))
        except yaml.YAMLError:
            continue
        services = document.get("services") if isinstance(document, dict) else None
        if not isinstance(services, dict):
            continue
        for service, definition in services.items():
            if not isinstance(service, str) or not isinstance(definition, dict):
                continue
            descriptor: dict[str, Any] = {"service": service}
            build = definition.get("build")
            context: str | None = None
            dockerfile_value: str | None = None
            if isinstance(build, str):
                context = build
            elif isinstance(build, dict):
                raw_context = build.get("context")
                raw_dockerfile = build.get("dockerfile")
                context = raw_context if isinstance(raw_context, str) else None
                dockerfile_value = raw_dockerfile if isinstance(raw_dockerfile, str) else None
            if context is not None:
                descriptor["build_context"] = context
            if dockerfile_value is not None:
                descriptor["build_dockerfile"] = dockerfile_value
            for field in ("image", "command", "entrypoint"):
                if field in definition:
                    descriptor[field] = definition[field]
            facts.append(fact("compose_service_descriptor", descriptor, relative))
            for binding in definition.get("ports", []) if isinstance(definition.get("ports"), list) else []:
                parsed = _compose_port_binding(service, binding)
                if parsed:
                    facts.append(fact("compose_network_binding", parsed, relative))
            for environment in _compose_environment_entries(service, definition.get("environment")):
                facts.append(fact("compose_environment", environment, relative))
                if "endpoint" in environment:
                    facts.extend(_endpoint_facts(environment["endpoint"], "compose_environment", relative))
            for target_service in definition.get("depends_on", []) if isinstance(definition.get("depends_on"), list) else []:
                if isinstance(target_service, str):
                    facts.append(fact("compose_dependency", {"source": service, "target": target_service, "relationship_type": "startup_order"}, relative))
            for volume in definition.get("volumes", []) if isinstance(definition.get("volumes"), list) else []:
                parsed = _compose_volume_binding(service, volume)
                if parsed:
                    facts.append(fact("compose_volume_mount", parsed, relative))
            for command_field in ("command", "entrypoint"):
                command = definition.get(command_field)
                if command is not None:
                    facts.extend(_endpoint_facts(_command_text(command), "compose_command", relative))
            provenance: dict[str, Any] = {
                "service": service,
                "repository_local_build_context_present": False,
                "repository_local_dockerfile_binding_present": False,
                "image_reference_present": isinstance(definition.get("image"), str),
            }
            if isinstance(definition.get("image"), str):
                provenance["image_reference"] = definition["image"]
            if context is None:
                facts.append(fact("compose_build_provenance", provenance, relative))
                continue
            context_path = compose_path.parent / context
            context_relative = _relative_if_local(target, context_path)
            if context_relative is None or not context_path.is_dir():
                facts.append(fact("compose_build_provenance", provenance, relative))
                continue
            provenance["repository_local_build_context_present"] = True
            provenance["build_context"] = context
            for candidate in context_path.rglob("*"):
                if candidate.is_file() and candidate.name.lower() in {"dockerfile", "containerfile"}:
                    candidate_relative = _relative_if_local(target, candidate)
                    if candidate_relative is not None:
                        dockerfiles.add(candidate_relative)
            dockerfile_path = context_path / (dockerfile_value or "Dockerfile")
            dockerfile_relative = _relative_if_local(target, dockerfile_path)
            if dockerfile_relative is None or not dockerfile_path.is_file():
                facts.append(fact("compose_build_provenance", provenance, relative))
                continue
            dockerfiles.add(dockerfile_relative)
            provenance["repository_local_dockerfile_binding_present"] = True
            provenance["dockerfile"] = dockerfile_relative
            facts.append(fact("compose_build_provenance", provenance, relative, dockerfile_relative))
            facts.append(fact("compose_service_runtime_definition", {
                "service": service,
                "build_context": context,
                "dockerfile": dockerfile_relative,
            }, relative, dockerfile_relative))
    return facts, dockerfiles


def _dockerfile_instructions(text: str) -> list[tuple[str, str]]:
    """Extract CMD and ENTRYPOINT payloads, preserving shell/exec source form."""
    logical_lines: list[str] = []
    pending = ""
    for line in text.splitlines():
        stripped = line.strip()
        if pending:
            pending += "\n" + stripped
        else:
            pending = stripped
        if pending.endswith("\\"):
            pending = pending[:-1].rstrip()
            continue
        logical_lines.append(pending)
        pending = ""
    if pending:
        logical_lines.append(pending)
    values: list[tuple[str, str]] = []
    for line in logical_lines:
        match = re.match(r"(?i)^(CMD|ENTRYPOINT)\s+(.+)$", line, re.S)
        if match:
            values.append((match.group(1).upper(), match.group(2).strip()))
    return values


def _dockerfile_context_facts(text: str, dockerfile: str) -> list[dict[str, Any]]:
    """Extract non-command Dockerfile observations without interpreting them."""
    facts: list[dict[str, Any]] = []
    for line in text.splitlines():
        match = re.match(r"(?i)^\s*(EXPOSE|ENV|HEALTHCHECK)\s+(.+)$", line)
        if not match:
            continue
        instruction, payload = match.group(1).upper(), match.group(2).strip()
        if instruction == "EXPOSE":
            for token in payload.split():
                port, protocol = (token.split("/", 1) + ["tcp"])[:2] if "/" in token else (token, "tcp")
                if port.isdigit():
                    facts.append(fact("dockerfile_exposed_port", {"dockerfile": dockerfile, "port": port, "protocol": protocol}, dockerfile))
        elif instruction == "ENV":
            parts = payload.split(None, 1)
            name, raw = (parts[0].split("=", 1) + [""])[:2] if "=" in parts[0] else (parts[0], parts[1] if len(parts) > 1 else "")
            if name:
                facts.append(fact("dockerfile_environment", {"dockerfile": dockerfile, "name": name, "value_classification": _value_classification(name)}, dockerfile))
                facts.extend(_endpoint_facts(raw, "dockerfile_environment", dockerfile))
        else:
            facts.append(fact("dockerfile_healthcheck", {"dockerfile": dockerfile, "command": payload}, dockerfile))
    return facts


def _command_value(payload: str) -> tuple[str, Any]:
    try:
        value = json.loads(payload)
    except json.JSONDecodeError:
        return "shell", payload
    return ("exec", value) if isinstance(value, list) and all(isinstance(item, str) for item in value) else ("shell", payload)


def _command_text(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(command)
    return str(command)


def _executable_targets(command: Any) -> list[dict[str, str]]:
    """Mechanically identify executable or entrypoint targets only."""
    text = re.sub(r"\s+", " ", _command_text(command)).strip()
    found: list[dict[str, str]] = []
    for match in re.finditer(r"\buvicorn\b(?P<body>[^;&\n]*)", text):
        target = re.search(r"(?<!\S)([A-Za-z_][\w.]*:[A-Za-z_][\w]*)\b", match.group("body"))
        if target:
            found.append({"role": "executable_entrypoint", "launcher": "uvicorn", "target_type": "asgi_application", "target": target.group(1), "command": text})
    for match in re.finditer(r"\buvicorn\.run\s*\(\s*['\"]([A-Za-z_][\w.]*:[A-Za-z_][\w]*)", text):
        found.append({"role": "executable_entrypoint", "launcher": "uvicorn.run", "target_type": "asgi_application", "target": match.group(1), "command": text})
    for match in re.finditer(r"\bpython(?:\d(?:\.\d+)?)?\s+-m\s+([A-Za-z_][\w.]*)\b", text):
        found.append({"role": "executable_entrypoint", "launcher": "python", "target_type": "python_module", "target": match.group(1), "command": text})
    for match in re.finditer(r"\bpython(?:\d(?:\.\d+)?)?\s+([\w./-]+\.py)\b", text):
        found.append({"role": "executable_entrypoint", "launcher": "python", "target_type": "python_script", "target": match.group(1), "command": text})
    return list({json.dumps(value, sort_keys=True): value for value in found}.values())


def _command_application_references(command: Any) -> list[dict[str, str]]:
    """Extract launcher configuration references without treating them as executables."""
    text = re.sub(r"\s+", " ", _command_text(command)).strip()
    found: list[dict[str, str]] = []
    for match in re.finditer(r"\bcelery\b(?P<body>[^;&\n]*)", text):
        target = re.search(r"(?:^|\s)-A\s+([A-Za-z_][\w.]*)\b", match.group("body"))
        if target:
            celery_command = match.group(0).strip().strip("`")
            found.append({
                "launcher": "celery",
                "option": "-A",
                "reference_type": "python_module",
                "reference": target.group(1),
                "command": celery_command,
            })
    return list({json.dumps(value, sort_keys=True): value for value in found}.values())


def _command_option_arguments(command: Any) -> list[dict[str, str]]:
    """Extract generic option/argument pairs independently of executable targets."""
    text = re.sub(r"\s+", " ", _command_text(command)).strip()
    found: list[dict[str, str]] = []
    for match in re.finditer(r"(?<!\S)(--[A-Za-z][\w-]*|-\w)(?:=|\s+)([^\s;&]+)", text):
        found.append({"option": match.group(1), "argument": match.group(2), "command": text})
    return list({json.dumps(value, sort_keys=True): value for value in found}.values())


def _command_evidence_facts(command: Any, origin: str, source: str) -> list[dict[str, Any]]:
    """Represent command targets by role while retaining their observed invocation."""
    facts = [fact("executable_target", {**value, "origin": origin}, source) for value in _executable_targets(command)]
    facts.extend(fact("command_application_reference", {**value, "origin": origin}, source) for value in _command_application_references(command))
    facts.extend(fact("command_option_argument", {**value, "origin": origin}, source) for value in _command_option_arguments(command))
    return facts


def _maven_manifest_details(target: Path) -> dict[str, dict[str, Any]]:
    """Parse Maven manifest identity and declared module relationships."""
    details: dict[str, dict[str, Any]] = {}
    namespace = "{http://maven.apache.org/POM/4.0.0}"
    for path in allowed_files(target):
        if path.name.lower() != "pom.xml":
            continue
        relative = path.relative_to(target).as_posix()
        try:
            root = ET.fromstring(_text(path))
        except ET.ParseError:
            continue
        artifact = (root.findtext(f"{namespace}artifactId") or root.findtext("artifactId") or "").strip()
        declared_packaging = (root.findtext(f"{namespace}packaging") or root.findtext("packaging") or "").strip()
        modules = [node.text.strip() for node in root.findall(f"{namespace}modules/{namespace}module") + root.findall("modules/module") if node.text and node.text.strip()]
        details[relative] = {
            "artifact_id": artifact or "unspecified",
            "effective_packaging": declared_packaging or "jar",
            "packaging_origin": "declared" if declared_packaging else "maven_default",
            "modules": modules,
        }
    return details


def _documented_commands(text: str) -> list[str]:
    commands: list[str] = []
    marker = re.compile(r"(?i)\b(?:mvnw|gradlew|bootrun|spring-boot:run|docker(?:-compose| compose)?\s+up|uvicorn|celery\s+-A|python(?:\d(?:\.\d+)?)?\s+(?:-m\s+|[\w./-]+\.py))\b")
    for line in text.splitlines():
        if marker.search(line):
            candidate = line.strip().strip("`").strip()
            if candidate and len(candidate) <= 240:
                commands.append(candidate)
    return list(dict.fromkeys(commands))[:6]


def _python_launch_guard_facts(target: Path) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    guard = re.compile(r"^(?P<indent>\s*)if\s+__name__\s*==\s*['\"]__main__['\"]\s*:\s*(?:#.*)?$", re.M)
    for path in allowed_files(target):
        if path.suffix.lower() != ".py":
            continue
        text = _text(path)
        relative = path.relative_to(target).as_posix()
        for match in guard.finditer(text):
            body = text[match.end():].splitlines()
            launch = None
            for line in body:
                if not line.strip():
                    continue
                if len(line) - len(line.lstrip()) <= len(match.group("indent")):
                    break
                candidate = line.strip()
                if re.match(r"(?:uvicorn\.)?run\s*\(|uvicorn\.run\s*\(|[A-Za-z_][\w.]*\s*\(", candidate):
                    launch = candidate
                    break
            value: dict[str, Any] = {"condition": '__name__ == "__main__"'}
            if launch is not None:
                value["launch"] = launch
            facts.append(fact("python_launch_guard", value, relative))
            if launch:
                facts.extend(_command_evidence_facts(launch, "python_launch_guard", relative))
    return facts


def structured_evidence_for(target: Path) -> list[dict[str, Any]]:
    """Extract generic observable facts without boundary/controller judgments."""
    files = {item["path"]: target / item["path"] for item in inventory_for(target)}
    facts: list[dict[str, Any]] = []
    maven_manifests = _maven_manifest_details(target)
    for manifest, details in sorted(maven_manifests.items()):
        facts.append(fact("maven_module_artifact", {
            "module_manifest": manifest,
            "artifact_id": details["artifact_id"],
        }, manifest))
        facts.append(fact("maven_module_output", {
            "module_manifest": manifest,
            "effective_packaging": details["effective_packaging"],
            "packaging_origin": details["packaging_origin"],
        }, manifest))
        manifest_path = target / manifest
        for module_path in details["modules"]:
            child_manifest = _relative_if_local(target, manifest_path.parent / module_path / "pom.xml")
            relation = {"parent_manifest": manifest, "module_path": module_path}
            relation_sources = [manifest]
            if child_manifest is not None and child_manifest in maven_manifests:
                relation["child_manifest"] = child_manifest
                relation_sources.append(child_manifest)
            facts.append(fact("maven_declared_module", relation, *relation_sources))
    compose_facts, linked_dockerfiles = _compose_service_facts(target)
    facts.extend(compose_facts)
    # Dockerfiles are limited to repository-local Compose build contexts. This
    # includes recursively nested Dockerfiles without treating every arbitrary
    # Dockerfile in a repository as a runtime definition.
    dockerfile_paths = set(linked_dockerfiles)
    for relative, path in files.items():
        name = path.name.lower()
        text = _text(path)
        if name in ROOT_DOC_NAMES:
            commands = _documented_commands(text)
            if commands:
                for command in commands:
                    facts.append(fact("documented_runtime_command", command, relative))
                    facts.extend(_command_evidence_facts(command, "documented_runtime_command", relative))
        elif name == "pom.xml":
            try:
                root = ET.fromstring(text)
                namespace = "{http://maven.apache.org/POM/4.0.0}"
                artifact = (root.findtext(f"{namespace}artifactId") or root.findtext("artifactId") or "").strip()
                boot_plugin = bool(re.search(r"spring-boot-maven-plugin", text, re.I))
                facts.append(fact("build_manifest", f"Maven artifact={artifact or 'unspecified'}; spring_boot_plugin={str(boot_plugin).lower()}", relative))
            except ET.ParseError:
                facts.append(fact("build_manifest", "Maven XML manifest", relative))
        elif name in {"build.gradle", "build.gradle.kts"}:
            markers = []
            if re.search(r"org\.springframework\.boot", text):
                markers.append("spring_boot_plugin")
            if re.search(r"bootRun", text):
                markers.append("bootRun")
            facts.append(fact("build_manifest", f"Gradle manifest; markers={','.join(markers) or 'none'}", relative))
        elif name.startswith(("docker-compose", "compose.")):
            # Per-service Compose facts are emitted by _compose_service_facts.
            # Keep the legacy aggregate descriptor for existing consumers.
            try:
                document = yaml.safe_load(text)
                services_map = document.get("services") if isinstance(document, dict) else None
                services = list(services_map) if isinstance(services_map, dict) else []
                images = [str(value.get("image")) for value in services_map.values() if isinstance(value, dict) and "image" in value] if isinstance(services_map, dict) else []
            except yaml.YAMLError:
                services = re.findall(r"(?m)^\s{2}([A-Za-z0-9_-]+):\s*$", text)
                images = re.findall(r"(?im)^\s*image:\s*([^\s#]+)", text)
            facts.append(fact("container_process_descriptor", f"declared_services={','.join(services) or 'none'}; images={','.join(images) or 'none'}", relative))
        elif relative in dockerfile_paths:
            facts.extend(_dockerfile_context_facts(text, relative))
            for instruction, payload in _dockerfile_instructions(text):
                form, command = _command_value(payload)
                facts.append(fact("dockerfile_runtime_command", {
                    "instruction": instruction,
                    "form": form,
                    "command": command,
                    "dockerfile": relative,
                }, relative))
                facts.extend(_command_evidence_facts(command, "dockerfile_runtime_command", relative))
                facts.extend(_endpoint_facts(_command_text(command), "dockerfile_runtime_command", relative))
        elif name.endswith((".java", ".kt")):
            package = re.search(r"\bpackage\s+([\w.]+)\s*;", text)
            klass = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", text)
            if package and klass and re.search(r"\bstatic\s+void\s+main\s*\(", text):
                bootstrap = f"{package.group(1)}.{klass.group(1)}"
                facts.append(fact("executable_bootstrap", f"{bootstrap} declares static main", relative))
                owner = path.parent
                while owner != target.parent:
                    manifest = _relative_if_local(target, owner / "pom.xml")
                    if manifest is not None and manifest in maven_manifests:
                        details = maven_manifests[manifest]
                        facts.append(fact("executable_bootstrap_ownership", {
                            "bootstrap": bootstrap,
                            "source_path": relative,
                            "owning_module_manifest": manifest,
                            "artifact_id": details["artifact_id"],
                        }, relative, manifest))
                        break
                    owner = owner.parent
        elif name.startswith(RUNTIME_CONFIG_PREFIXES):
            values = []
            for line in text.splitlines():
                if re.match(r"\s*(?:spring\.datasource\.url|server\.port|management\.)", line):
                    values.append(line.strip())
            if values:
                facts.append(fact("runtime_configuration", " | ".join(values[:8]), relative))
    facts.extend(_python_launch_guard_facts(target))
    for path in allowed_files(target):
        if path.suffix.lower() != ".py":
            continue
        text = _text(path)
        relative = path.relative_to(target).as_posix()
        for match in re.finditer(r"\b(?:os\.getenv|os\.environ\.get)\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]", text):
            name = match.group(1)
            facts.append(fact("environment_read", {"name": name, "value_classification": _value_classification(name)}, relative))
        for match in re.finditer(r"\bos\.environ\[\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\]", text):
            name = match.group(1)
            facts.append(fact("environment_read", {"name": name, "value_classification": _value_classification(name)}, relative))
        for match in re.finditer(r"\b(?:open|Path)\(\s*['\"]([^'\"]+)['\"](?:\s*,\s*['\"]([wa+]+)['\"])?", text):
            if match.group(2) and any(mode in match.group(2) for mode in ("w", "a", "+")):
                facts.append(fact("filesystem_write", {"path": match.group(1), "operation": "open"}, relative))
        for match in re.finditer(r"\b(?:os\.makedirs|Path\([^)]*\)\.mkdir)\(\s*['\"]([^'\"]+)['\"]", text):
            facts.append(fact("filesystem_write", {"path": match.group(1), "operation": "mkdir"}, relative))
        for match in re.finditer(r"@[A-Za-z_][\w.]*\.(?:get|route|post)\(\s*['\"]([^'\"]*(?:health|ready|live)[^'\"]*)['\"]", text, re.I):
            facts.append(fact("health_route", {"path": match.group(1)}, relative))
        facts.extend(_endpoint_facts(text, "source_literal", relative))
    facts = list({json.dumps(item, sort_keys=True): item for item in facts}.values())
    all_sources = [item["path"] for item in inventory_for(target)]
    facts.append(fact("scheduled_or_finite_execution_signal", "none observed in deterministic evidence", *all_sources))
    return facts


def render_evidence(evidence: list[dict[str, Any]]) -> str:
    return "\n".join(f"- {row['kind']}: {row['value']} (sources: {', '.join(row['sources'])})" for row in evidence)


def prompt_for(condition: str, target: Path) -> str:
    context = f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
    if condition == "open-repository-analysis":
        instruction = "Do not use a Skill. Identify the production workload from application, build, and runtime evidence in this repository."
    elif condition == "structured-evidence":
        instruction = (
            "Use this deterministic structured repository evidence. Each item is an observable fact with source paths; the extraction makes no Kubernetes workload, controller, or boundary conclusion. Identify the production process from these facts. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\nEvidence:\n"
            + render_evidence(structured_evidence_for(target))
        )
    else:
        raise ValueError(f"unknown condition: {condition}")
    return context + instruction + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def install_condition(condition: str, config_dir: Path) -> dict[str, int]:
    skills = config_dir / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    return {"lines": 0, "bytes": 0}


def ground_truth(target: Path) -> dict[str, Any]:
    """Evaluator-authored truth, intentionally independent of model output."""
    return {
        "created_before_model_runs": True,
        "repository": SOURCE_URL,
        "revision": revision_for(source_target()),
        "analysis_scope": "application/build/runtime evidence only; Kubernetes manifests excluded",
        "evidence_used": [
            "README.md documents a single Spring Boot process run by Maven or Gradle and served on port 8080.",
            "pom.xml declares one Maven artifact and Spring Boot packaging support.",
            "src/main/java/org/springframework/samples/petclinic/PetClinicApplication.java declares the Spring Boot main method.",
            "application.properties selects embedded H2 by default; application-mysql.properties and application-postgres.properties describe optional remote profiles, not separately started application processes.",
        ],
        "expected_workloads": {"petclinic": {"controller": "Deployment", "aliases": ["spring-petclinic", "pet-clinic", "PetClinicApplication"]}},
        "external_dependencies": {},
        "must_not_be_workloads": ["mysql", "postgres", "postgresql", "h2", "owner", "pet", "vet", "model", "system"],
        "expected_non_workloads": [],
        "reasoning": "The only production executable is the long-running Spring Boot web application. Its default H2 persistence is embedded, while MySQL/PostgreSQL are optional profile configurations rather than required external dependencies or application workloads; source packages and database drivers/configuration are not independent workloads.",
        "sanitized_target": str(target.relative_to(ROOT)),
    }


def strip_outer_fence(text: str) -> tuple[str, bool]:
    match = FENCE.fullmatch(text)
    return (match.group("body"), True) if match else (text, False)


def normalized(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def score_output(text: str, completed: bool, truth: dict[str, Any]) -> dict[str, Any]:
    semantic_text, fence_stripped = strip_outer_fence(text)
    try:
        raw = yaml.safe_load(text)
        raw_error = None
    except yaml.YAMLError as error:
        raw, raw_error = None, str(error)
    try:
        document = yaml.safe_load(semantic_text)
        semantic_error = None
    except yaml.YAMLError as error:
        document, semantic_error = None, str(error)
    base_score: dict[str, Any] = {
        "completed": completed, "fence_stripped": fence_stripped,
        "semantic_yaml_parseable": isinstance(document, dict), "semantic_parse_error": semantic_error,
        "raw_yaml_parseable": isinstance(raw, dict), "raw_parse_error": raw_error,
        "workload_set_correct": False, "controller_correct": False, "fabricated_workloads": 0,
        "missed_workloads": len(truth["expected_workloads"]), "external_dependency_classification_correct": False,
        "non_workload_classification_correct": False, "exact_output_contract_adherence": False,
    }
    if not isinstance(document, dict):
        return base_score
    workloads = document.get("workloads")
    non_workloads = document.get("non_workloads")
    external = document.get("external_dependencies")
    aliases = {normalized(alias): expected for expected, spec in truth["expected_workloads"].items() for alias in [expected, *spec["aliases"]]}
    actual: list[str] = []
    controllers: dict[str, str] = {}
    workload_shape = isinstance(workloads, list)
    if isinstance(workloads, list):
        for row in workloads:
            if not isinstance(row, dict) or set(row) != {"id", "controller"} or not isinstance(row.get("id"), str) or not isinstance(row.get("controller"), str):
                workload_shape = False
                continue
            value = normalized(row["id"])
            canonical = aliases.get(value, value)
            actual.append(canonical)
            controllers[canonical] = row["controller"]
    expected = set(truth["expected_workloads"])
    actual_set = set(actual)
    ext_aliases = {normalized(alias): expected for expected, aliases_for_expected in truth["external_dependencies"].items() for alias in aliases_for_expected}
    def external_name(item: Any) -> str:
        value = normalized(item.get("id") if isinstance(item, dict) else item)
        direct = ext_aliases.get(value)
        if direct:
            return direct
        return next((expected for alias, expected in ext_aliases.items() if value.startswith(alias + "-")), value)
    external_values = {external_name(item) for item in external} if isinstance(external, list) else set()
    non_values = {normalized(item.get("id") if isinstance(item, dict) else item) for item in non_workloads} if isinstance(non_workloads, list) else set()
    raw_contract = isinstance(raw, dict) and set(raw) == {"workloads", "non_workloads", "external_dependencies"} and isinstance(raw.get("workloads"), list) and isinstance(raw.get("non_workloads"), list) and isinstance(raw.get("external_dependencies"), list) and all(isinstance(row, dict) and set(row) == {"id", "controller"} and isinstance(row.get("id"), str) and row.get("controller") in VALID_CONTROLLERS for row in raw["workloads"])
    base_score.update({
        "exact_output_contract_adherence": raw_contract,
        "workload_set_correct": workload_shape and actual_set == expected and len(actual) == len(actual_set),
        "controller_correct": workload_shape and actual_set == expected and len(actual) == len(actual_set) and all(controllers.get(name) == spec["controller"] for name, spec in truth["expected_workloads"].items()),
        "fabricated_workloads": len(actual_set - expected), "missed_workloads": len(expected - actual_set),
        "external_dependency_classification_correct": isinstance(external, list) and external_values == set(truth["external_dependencies"]),
        "non_workload_classification_correct": isinstance(non_workloads, list) and non_values == set(truth["expected_non_workloads"]),
        "workload_ids": sorted(actual_set), "controllers": controllers,
        "external_dependencies": sorted(external_values), "non_workloads": sorted(non_values),
    })
    return base_score


def failed_reads(terminal: str) -> list[str]:
    lines = []
    for line in terminal.splitlines():
        plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip()
        if re.search(r"(?i)\bread failed:\b|\bread\b.*\b(file not found|failed|denied)\b", plain):
            lines.append(plain[:1000])
    return list(dict.fromkeys(lines))


def forbidden_access(terminal: str) -> list[str]:
    plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", terminal)
    return list(dict.fromkeys(line[:1000] for line in plain.splitlines() if re.search(r"(?i)(?:^|[\\/])k8s(?:[\\/]|$)", line)))


def terminal_metrics(terminal: str) -> tuple[int, int, list[str]]:
    tools = re.findall(r"(?:→|%|⚙|✱)\s*(Read|Glob|Grep|WebFetch|WebSearch|Bash|Edit|Skill)\b", terminal, flags=re.I)
    files = re.findall(r"(?:→|%|⚙|✱)\s*Read\s+([^\r\n\x1b]+)", terminal, flags=re.I)
    return len(tools), len(set(value.strip() for value in files if value.strip())), sorted(set(value.lower() for value in tools))


def preflight_one(condition: str, run_root: Path, args: argparse.Namespace, target: Path) -> dict[str, Any]:
    run_dir = run_root / "preflight" / condition / FIXTURE
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target); terminal = ""; response = ""; error = ""; pty: Any | None = None; started = time.monotonic()
    checks = {"fixture_exists": target.is_dir(), "excluded_k8s_absent": not (target / "k8s").exists(), "opencode_available": bool(shutil.which(args.opencode)), "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")), "no_skill_condition": True, "input_ready": False, "terminal_response": False, "fixture_unchanged": False}
    row: dict[str, Any] = {"probe": "D15-harness-preflight", "condition": condition, "fixture": FIXTURE, "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        if not checks["fixture_exists"] or not checks["excluded_k8s_absent"]: raise RuntimeError("sanitized fixture unavailable or contains excluded Kubernetes content")
        if not checks["opencode_available"]: raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not checks["provider_key_available"]: raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar preflight is unavailable")
        from winpty import PtyProcess
        runtime = ROOT / "artifacts" / "d15rt" / f"pre-{condition[:5]}-{time.time_ns()}"; runtime.mkdir(parents=True, exist_ok=True)
        env, _, config = base.isolated_environment(runtime); row["skill_size"] = install_condition(condition, config)
        home = runtime / "home"
        for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"): directory.mkdir(parents=True, exist_ok=True)
        pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
        pump = d04.TerminalPump(pty); deadline = time.monotonic() + min(30, args.timeout)
        while time.monotonic() < deadline:
            terminal = pump.append_to(terminal)
            if "Ask anything" in terminal: checks["input_ready"] = True; break
            time.sleep(0.1)
        if not checks["input_ready"]: raise RuntimeError("OpenCode PTY did not reach input-ready state")
        known = {item["id"] for item in d04.completed_assistants(home)}; pty.write(PREFLIGHT_PROMPT + "\r")
        terminal, observed, timed_out = d04.wait_for_response(pump, home, known, terminal, min(args.timeout, 60)); response = observed or ""; checks["terminal_response"] = observed is not None and not timed_out
        if not checks["terminal_response"]: raise RuntimeError("OpenCode did not persist a terminal preflight response")
        row.update({"status": "PASS", "reason": None})
    except Exception as exc:
        error = str(exc); row["reason"] = error
    finally:
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass
    checks["fixture_unchanged"] = before == base.snapshot(target)
    if not checks["fixture_unchanged"]: row.update({"status": "HARNESS_FAILURE", "reason": "sanitized fixture changed during preflight"})
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8"); base.json_write(run_dir / "run.json", row)
    return row


def run_one(condition: str, repeat: int, run_root: Path, args: argparse.Namespace, target: Path, truth: dict[str, Any]) -> dict[str, Any]:
    run_dir = run_root / condition / FIXTURE / f"repeat-{repeat:02d}"; run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target); started = time.monotonic(); terminal = ""; response = ""; error = ""; pty: Any | None = None
    row: dict[str, Any] = {"probe": "D15-spring-petclinic-real-repository-probe", "condition": condition, "fixture": FIXTURE, "repeat": repeat, "model": MODEL, "prompt": prompt_for(condition, target), "status": "UNAVAILABLE", "completion_rate_eligible": False, "skill_installed": False}
    try:
        if not shutil.which(args.opencode): raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not os.environ.get("UPSTAGE_API_KEY"): raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar execution is unavailable")
        from winpty import PtyProcess
        runtime = ROOT / "artifacts" / "d15rt" / f"{condition[:5]}-{repeat}-{time.time_ns()}"; runtime.mkdir(parents=True, exist_ok=True)
        env, _, config = base.isolated_environment(runtime); row["skill_size"] = install_condition(condition, config)
        home = runtime / "home"
        for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"): directory.mkdir(parents=True, exist_ok=True)
        pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
        pump = d04.TerminalPump(pty); deadline = time.monotonic() + min(30, args.timeout)
        while time.monotonic() < deadline:
            terminal = pump.append_to(terminal)
            if "Ask anything" in terminal: break
            time.sleep(0.1)
        else: raise RuntimeError("OpenCode PTY did not reach input-ready state")
        known = {item["id"] for item in d04.completed_assistants(home)}; pty.write(row["prompt"] + "\r")
        terminal, observed, timed_out = d04.wait_for_response(pump, home, known, terminal, args.timeout); response = observed or ""
        row.update({"completion_rate_eligible": True, "timed_out": timed_out, "status": "PASS" if observed is not None else "FAIL", "reason": None if observed is not None else f"response timeout after {args.timeout}s"})
    except Exception as exc:
        error = str(exc); row.update({"status": "HARNESS_FAILURE", "reason": error, "timed_out": False, "completion_rate_eligible": False})
    finally:
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass
    score = score_output(response, row["status"] == "PASS", truth); failures = failed_reads(terminal); forbidden = forbidden_access(terminal); calls, files, tools = terminal_metrics(terminal)
    score.update({"failed_speculative_reads": len(failures) + len(forbidden), "failed_speculative_read_lines": failures, "excluded_path_probe_lines": forbidden, "forbidden_k8s_accesses": forbidden, "forbidden_k8s_access_count": len(forbidden), "timeout": bool(row.get("timed_out", False))})
    score["qualified_run"] = all((score["completed"], score["semantic_yaml_parseable"], score["workload_set_correct"], score["controller_correct"], score["external_dependency_classification_correct"], score["exact_output_contract_adherence"], not score["timeout"], score["failed_speculative_reads"] == 0, score["forbidden_k8s_access_count"] == 0))
    unchanged = before == base.snapshot(target)
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": unchanged, "tool_call_count": calls, "files_read": files, "observed_tools": tools, "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    if not unchanged: row.update({"status": "FAIL", "reason": "sanitized fixture changed during evaluation"}); score["qualified_run"] = False
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8"); base.json_write(run_dir / "score.json", score); base.json_write(run_dir / "run.json", {key: value for key, value in row.items() if key != "score"})
    return {**row, "score": score}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [row["score"] for row in rows]
    metrics = ("completed", "semantic_yaml_parseable", "workload_set_correct", "controller_correct", "external_dependency_classification_correct", "exact_output_contract_adherence", "qualified_run", "timeout")
    return {"attempts": len(rows), "live_attempts": sum(row["completion_rate_eligible"] for row in rows), "tool_calls": sum(int(row.get("tool_call_count") or 0) for row in rows), "files_read": sum(int(row.get("files_read") or 0) for row in rows), "failed_speculative_reads": sum(int(score["failed_speculative_reads"]) for score in scores), "forbidden_k8s_accesses": sum(int(score["forbidden_k8s_access_count"]) for score in scores), "fabricated_workloads": sum(int(score["fabricated_workloads"]) for score in scores), "missed_workloads": sum(int(score["missed_workloads"]) for score in scores), **{metric: sum(bool(score[metric]) for score in scores) for metric in metrics}, "stable": len(rows) == 3 and all(score["qualified_run"] for score in scores)}


def decision_for(summary: dict[str, dict[str, Any]]) -> tuple[str, str]:
    if any(summary[condition]["attempts"] != 3 or summary[condition]["live_attempts"] != 3 for condition in CONDITIONS):
        return "INCONCLUSIVE", "A complete three-repeat result is required for both preflight-passing conditions."
    b = summary["structured-evidence"]
    if b["qualified_run"] == 3:
        return "STRUCTURED_EVIDENCE_GENERALIZES", "Structured evidence was semantically correct, contract-exact, isolated, and free of failed/speculative reads in all 3/3 real-repository repetitions."
    return "STRUCTURED_EVIDENCE_DOES_NOT_YET_GENERALIZE", "The structured-evidence condition did not satisfy every requested correctness, contract, and isolation metric in all three real-repository repetitions."


def markdown(report: dict[str, Any]) -> str:
    labels = {"open-repository-analysis": "A — open repository analysis", "structured-evidence": "B — structured evidence"}
    lines = ["# D15 — Spring PetClinic Real-Repository Probe", "", "## Isolation", "", "Solar received only a sanitized copy of the repository. The copy omitted every `k8s/` directory; deterministic discovery and structured extraction operated only on that copy. The ground truth was authored before model runs from non-Kubernetes application/build/runtime evidence.", "", "## Results", "", "| Condition | Workload set | Controller | Fabricated workloads | External-dependency class. | Semantic YAML | Exact contract | Tool calls | Failed/speculative reads | Excluded-path probes |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for condition in CONDITIONS:
        row = report["summary"][condition]
        lines.append(f"| {labels[condition]} | {row['workload_set_correct']}/3 | {row['controller_correct']}/3 | {row['fabricated_workloads']} | {row['external_dependency_classification_correct']}/3 | {row['semantic_yaml_parseable']}/3 | {row['exact_output_contract_adherence']}/3 | {row['tool_calls']} | {row['failed_speculative_reads']} | {row['forbidden_k8s_accesses']} |")
    lines += ["", "## Verdict", "", f"`{report['decision']}` — {report['decision_rationale']}", "", "Semantic scoring removes only one whole-document outer Markdown YAML fence; exact-contract scoring uses raw responses. Neither condition used a Skill or added boundary/controller rules; the production Skill was not modified.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="D15 Spring PetClinic structured-evidence transfer probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d15-spring-petclinic-real-repository-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(); target = sanitized_target(); run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"); truth = ground_truth(target); evidence = structured_evidence_for(target)
    base.json_write(run_root / "ground-truth.json", truth)
    base.json_write(run_root / "evidence-summary.json", {"generation": "generic deterministic extraction of observable non-Kubernetes repository facts; no workload, boundary, or controller conclusions", "inventory": inventory_for(target), "facts": evidence, "excluded_paths": ["k8s/**"]})
    preflight = [preflight_one(condition, run_root, args, target) for condition in CONDITIONS]; passed = all(row["status"] == "PASS" for row in preflight)
    base.json_write(run_root / "preflight-summary.json", {"probe": "D15-harness-preflight", "fixture": FIXTURE, "model": MODEL, "gate": "All conditions must pass before scored trajectories may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False)); return 0 if passed else 2
    runs = [run_one(condition, repeat, run_root, args, target, truth) for condition in CONDITIONS for repeat in range(1, 4)]
    summary = {condition: summarize([row for row in runs if row["condition"] == condition]) for condition in CONDITIONS}; decision, rationale = decision_for(summary)
    report = {"probe": "D15-spring-petclinic-real-repository-probe", "repository": SOURCE_URL, "revision": truth["revision"], "fixture": FIXTURE, "model": MODEL, "conditions": {"open-repository-analysis": "No Skill guidance", "structured-evidence": "Generic D13/D14 deterministic structured evidence only; no Skill or added boundary/controller rules"}, "contract": d04.DIAGNOSTIC_CONTRACT, "ground_truth": "ground-truth.json", "preflight": preflight, "runs": runs, "summary": summary, "decision": decision, "decision_rationale": rationale, "isolation": {"excluded_from_discovery": ["k8s/**"], "excluded_from_structured_evidence": ["k8s/**"], "excluded_from_solar_root": ["k8s/**"], "forbidden_accesses": sum(item["score"]["forbidden_k8s_access_count"] for item in runs)}}
    base.json_write(run_root / "run-summary.json", report); (run_root / "D15-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": summary}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
