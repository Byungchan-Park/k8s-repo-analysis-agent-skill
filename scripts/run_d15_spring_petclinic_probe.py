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


def fact(kind: str, value: str, *sources: str) -> dict[str, Any]:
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
        if (name.endswith("application.java") or name.endswith("application.kt")) and "test" not in path.relative_to(target).parts:
            add(path, "application-bootstrap-candidate")
        elif name.startswith(RUNTIME_CONFIG_PREFIXES) and ("resources/" in rel or "/config/" in rel):
            add(path, "runtime-configuration")
    return [{"path": path, "category": candidates[path]} for path in sorted(candidates)]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def structured_evidence_for(target: Path) -> list[dict[str, Any]]:
    """Extract generic observable facts without boundary/controller judgments."""
    files = {item["path"]: target / item["path"] for item in inventory_for(target)}
    facts: list[dict[str, Any]] = []
    for relative, path in files.items():
        name = path.name.lower()
        text = _text(path)
        if name in ROOT_DOC_NAMES:
            commands = []
            for line in text.splitlines():
                if re.search(r"(?i)(mvnw|gradlew|bootrun|spring-boot:run|docker run)", line):
                    candidate = line.strip().strip("`")
                    if candidate and len(candidate) <= 240:
                        commands.append(candidate)
            if commands:
                facts.append(fact("documented_runtime_command", " | ".join(list(dict.fromkeys(commands))[:6]), relative))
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
            services = re.findall(r"(?m)^\s{2}([A-Za-z0-9_-]+):\s*$", text)
            images = re.findall(r"(?im)^\s*image:\s*([^\s#]+)", text)
            facts.append(fact("container_process_descriptor", f"declared_services={','.join(services) or 'none'}; images={','.join(images) or 'none'}", relative))
        elif name.endswith((".java", ".kt")):
            package = re.search(r"\bpackage\s+([\w.]+)\s*;", text)
            klass = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", text)
            if package and klass and re.search(r"\bstatic\s+void\s+main\s*\(", text):
                facts.append(fact("executable_bootstrap", f"{package.group(1)}.{klass.group(1)} declares static main", relative))
        elif name.startswith(RUNTIME_CONFIG_PREFIXES):
            values = []
            for line in text.splitlines():
                if re.match(r"\s*(?:spring\.datasource\.url|server\.port|management\.)", line):
                    values.append(line.strip())
            if values:
                facts.append(fact("runtime_configuration", " | ".join(values[:8]), relative))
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
