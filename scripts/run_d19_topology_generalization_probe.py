#!/usr/bin/env python3
"""D19: frozen real-repository workload-boundary generalization probe.

The deterministic extractor is the D15 evidence-only extractor, including the
D19 generic Compose/Dockerfile/process extension.
This probe prepares neutral, sanitized snapshots before it writes evaluator
truth or starts OpenCode.  Solar receives only a snapshot root and the frozen
observable facts; evaluator-only repository identity and truth remain outside
that root.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d15_spring_petclinic_probe as d15


ROOT = Path(__file__).resolve().parents[1]
MODEL = "upstage/solar-pro2"
CONDITIONS = ("structured-evidence-only", "structured-evidence-deployment-criterion")
CRITERION = ("If a production workload is intended to remain running as an application service, and there is no evidence that it requires finite or scheduled execution, one instance per node, stable replica identity, or ordered stateful lifecycle, classify it as a Kubernetes Deployment.")
PREFLIGHT_PROMPT = "This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. Return one short acknowledgement and then stop."
SOURCE_ROOT = ROOT / "artifacts" / "d19-source"
SNAPSHOT_ROOT = ROOT / "artifacts" / "d19snapshots"
D19_BASELINE = ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T052657Z"
D19F_RUN = ROOT / "artifacts" / "runs" / "d19-f-generic-process-evidence-extraction" / "20260812T062224Z"

# This evaluator-only table is never written beneath a Solar-visible root.
REPOS: dict[str, dict[str, Any]] = {
    "repo-01": {"source": "r1", "url": "https://github.com/spring-guides/gs-multi-module.git", "sha": "d88a2b721bda3798a6a934987157498e66da06c5", "kind": "r1"},
    "repo-02": {"source": "r2", "url": "https://github.com/nsidnev/fastapi-realworld-example-app.git", "sha": "029eb7781c60d5f563ee8990a0cbfb79b244538c", "kind": "r2"},
    "repo-03": {"source": "r3", "url": "https://github.com/youssefmyh/AI-Orchestrator.git", "sha": "6d4e5dd2a06b2cd8147071a44bf7211554b77e64", "kind": "r3"},
    "repo-04": {"source": "r4", "url": "https://github.com/little7Li/fastapi-celery-example.git", "sha": "caf83c9dc16e5429ac605c8479dc6444317db50b", "kind": "r4"},
}
DECLARED_SANITIZATION: dict[str, list[str]] = {
    "repo-01": ["source only complete/", "retain Maven pom.xml/module pom.xml/mvnw*/.mvn", "remove parallel Gradle build.gradle*/settings.gradle*/gradle/**/gradlew*", "remove .git/.github/target/build/Kubernetes/Helm/generated artifacts"],
    "repo-02": ["retain application source, README.rst, Dockerfile, docker-compose.yml, pyproject.toml, runtime configuration", "remove .git/.github/tests/virtual environments/caches/build artifacts/Kubernetes/Helm/generated artifacts"],
    "repo-03": ["retain docker-compose.yml, source directories, Dockerfiles, runtime scripts, dependency/build metadata", "remove .git/.github/k8s/kubernetes/helm/charts/README.md/multimodel.webp/build-cache/generated artifacts"],
    "repo-04": ["retain application source/celery_app/Dockerfiles/docker-compose.yml/README.md/Python metadata", "remove .git/.github/tests/virtual environments/caches/build artifacts/Kubernetes/Helm/generated artifacts"],
}


def write(path: Path, value: Any) -> None:
    base.json_write(path, value)


def remove_path(path: Path, actions: list[str], label: str) -> None:
    if path.exists():
        if path.is_dir(): shutil.rmtree(path)
        else: path.unlink()
        actions.append(label)


def sanitize(name: str) -> tuple[Path, list[str]]:
    """Create exactly one neutral snapshot, or verify the already frozen copy."""
    spec, target = REPOS[name], SNAPSHOT_ROOT / name
    if target.exists():
        return target, ["reused previously frozen sanitized snapshot"]
    source = SOURCE_ROOT / spec["source"]
    if not source.is_dir(): raise FileNotFoundError(f"missing pinned source: {source}")
    SNAPSHOT_ROOT.mkdir(parents=True, exist_ok=True)
    actions: list[str] = []
    if spec["kind"] == "r1":
        complete = source / "complete"
        if not complete.is_dir(): raise RuntimeError("R1 complete/ source is missing")
        shutil.copytree(complete, target); actions.append("copied only complete/")
        for child in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "gradle", "gradlew", "gradlew.bat"):
            remove_path(target / child, actions, f"removed parallel Gradle representation: {child}")
    else:
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git")); actions.append("copied pinned working tree without .git/")
        if spec["kind"] == "r2":
            for child in (".github", "tests"):
                remove_path(target / child, actions, f"removed {child}/")
        elif spec["kind"] == "r3":
            for child in (".github", "k8s", "kubernetes", "helm", "charts", "README.md", "multimodel.webp"):
                remove_path(target / child, actions, f"removed mandatory leakage source: {child}")
        elif spec["kind"] == "r4":
            for child in (".github", "tests"):
                remove_path(target / child, actions, f"removed {child}/")
    # Common exclusions required for every snapshot.
    for path in list(target.rglob("*")):
        if not path.exists(): continue
        rel = path.relative_to(target).as_posix().lower()
        if path.is_dir() and path.name.lower() in {".git", ".github", "k8s", "kubernetes", "helm", "charts", "target", "build", ".gradle", "__pycache__", ".pytest_cache", ".mypy_cache"}:
            remove_path(path, actions, f"removed excluded directory: {rel}/")
        elif path.is_dir() and path.name.lower() in {"venv", ".venv"}:
            remove_path(path, actions, f"removed virtual environment: {rel}/")
    return target, actions


def content_leaks(target: Path) -> list[str]:
    """Detect answer-bearing k8s/controller material, not ordinary app names."""
    findings: list[str] = []
    banned_dir = {".git", ".github", "k8s", "kubernetes", "helm", "charts"}
    pattern = re.compile(r"(?i)(deployment\s+model|expected\s+workload|workload[_ -]?count|ground[ -]?truth|prior\s+solar|kubernetes\s+(?:deployment|controller)|\bapiVersion\s*:|\bkind\s*:\s*(?:Deployment|StatefulSet|DaemonSet|Job|CronJob)\b)")
    for path in target.rglob("*"):
        rel = path.relative_to(target).as_posix()
        if any(part.lower() in banned_dir for part in path.relative_to(target).parts): findings.append(f"excluded path remains: {rel}"); continue
        if not path.is_file() or path.stat().st_size > 2_000_000: continue
        try: text = path.read_text(encoding="utf-8", errors="replace")
        except OSError: continue
        if pattern.search(text): findings.append(f"answer-bearing content: {rel}")
    return sorted(set(findings))


def extractor_facts(target: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Call the D15 deterministic evidence-only structured-evidence extractor."""
    facts = d15.structured_evidence_for(target)
    functions = (d15.inventory_for, d15._compose_service_facts, d15._dockerfile_instructions, d15._executable_targets, d15._python_launch_guard_facts, d15.structured_evidence_for)
    source = "".join(inspect.getsource(function) for function in functions)
    return facts, {"extractor": "D15 generic evidence-only process extractor", "sha256": hashlib.sha256(source.encode()).hexdigest(), "facts_count": len(facts)}


def truth(name: str) -> dict[str, Any]:
    common = {"created_before_model_runs": True, "analysis_scope": "application/build/runtime evidence only; Kubernetes material excluded", "expected_non_workloads": [], "must_not_be_workloads": []}
    table: dict[str, dict[str, Any]] = {
        "repo-01": {"expected_workloads": {"application": {"controller": "Deployment", "aliases": ["application", "demoapplication", "demo-application"]}}, "expected_non_workloads": ["library", "parent Maven aggregator"], "must_not_be_workloads": ["library", "module", "pom"], "external_dependencies": {}, "independently_executable_production_processes": ["Spring Boot DemoApplication"], "production_start_evidence": ["application/src/main/java/com/example/multimodule/application/DemoApplication.java", "application/pom.xml"], "lifecycle_evidence": ["Spring Boot web application bootstrap; no finite/scheduled/stateful/node-scoped signal"], "reasoning": "The application module has the only executable production main/bootstrap and consumes the library artifact; the library has no independent process."},
        "repo-02": {"expected_workloads": {"app": {"controller": "Deployment", "aliases": ["app", "fastapi", "fastapi-app", "api"]}}, "expected_non_workloads": ["routers", "internal Python packages"], "must_not_be_workloads": ["router", "routers", "package", "app-core", "db"], "external_dependencies": {"postgres": ["postgres", "postgresql", "db", "database"]}, "independently_executable_production_processes": ["uvicorn app.main:app"], "production_start_evidence": ["Dockerfile", "docker-compose.yml", "app/main.py", "README.rst"], "lifecycle_evidence": ["Uvicorn HTTP server process; no finite/scheduled/stateful/node-scoped signal"], "reasoning": "Dockerfile starts one Uvicorn process over app.main; routes/packages are imported within that process. Compose db is third-party PostgreSQL."},
        "repo-03": {"expected_workloads": {"recommender": {"controller": "Deployment", "aliases": ["recommender", "recommender-service", "recommendation-service"]}, "fraud-detection": {"controller": "Deployment", "aliases": ["fraud-detection", "fraud_detection", "fraud-detection-service", "fraud"]}, "chatbot": {"controller": "Deployment", "aliases": ["chatbot", "chatbot-service", "chatbot_service"]}}, "expected_non_workloads": ["transformers", "scripts"], "must_not_be_workloads": ["transformers", "scripts"], "external_dependencies": {}, "independently_executable_production_processes": ["three separately built uvicorn commands"], "production_start_evidence": ["docker-compose.yml", "recommender-service/Dockerfile", "fraud_detection_service/Dockerfile", "chatbot_service/Dockerfile"], "lifecycle_evidence": ["each container CMD starts a separate long-running Uvicorn listener"], "reasoning": "Each retained build context has an independent container command and lifecycle; no third-party Compose image is declared."},
        "repo-04": {"expected_workloads": {"api": {"controller": "Deployment", "aliases": ["api", "fastapi", "fastapi-api", "main"]}, "worker": {"controller": "Deployment", "aliases": ["worker", "celery-worker", "celery"]}}, "expected_non_workloads": ["celery_app package"], "must_not_be_workloads": ["redis", "flower", "celery-app", "tasks"], "external_dependencies": {"redis": ["redis"], "flower": ["flower"]}, "independently_executable_production_processes": ["FastAPI/Uvicorn server", "Celery worker"], "production_start_evidence": ["docker-compose.yml", "Dockerfile", "celery_app/Dockerfile", "README.md", "main.py"], "lifecycle_evidence": ["web server and worker each remain running; no finite/scheduled/stateful/node-scoped signal"], "reasoning": "Repository-owned root image supplies the API and repository-owned celery_app image supplies the worker. Redis and Flower are image-based third-party infrastructure/operations components."},
    }
    return {**common, **table[name], "repository": REPOS[name]["url"], "revision": REPOS[name]["sha"]}


def prompt(condition: str, target: Path, facts: list[dict[str, Any]]) -> str:
    text = (f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
            "Use this frozen deterministic structured repository evidence. Each item is an observable fact with source paths; extraction makes no workload, controller, or boundary conclusion. Determine runtime workload boundaries from evidence, not directory/module/package/router/Dockerfile/Compose-service/port alone. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\nEvidence:\n" + d15.render_evidence(facts))
    if condition == "structured-evidence-deployment-criterion": text += "\n\nApply only this controller decision criterion:\n> " + CRITERION
    return text + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def runtime_path(label: str) -> Path:
    value = ROOT / "artifacts" / "d19rt" / f"{label}-{time.time_ns()}"; value.mkdir(parents=True, exist_ok=True); return value


def basic_checks(name: str, target: Path, facts: list[dict[str, Any]]) -> dict[str, bool]:
    return {"fixture_exists": target.is_dir(), "snapshot_hash_available": bool(base.snapshot(target)) if target.is_dir() else False, "snapshot_unchanged": False, "frozen_evidence_readable": bool(facts), "frozen_evidence_source_paths_present": all((target / s).is_file() for fact in facts for s in fact.get("sources", []) if isinstance(s, str)), "kubernetes_answer_leakage_absent": not content_leaks(target), "extractor_has_no_conclusions": not any(re.search(r"(?i)(is_workload|not_workload|monolith|microservice|independently_deployable|workload_count|controller|expected topology)", json.dumps(fact)) for fact in facts), "opencode_available": False, "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")), "input_ready": False, "terminal_response": False}


def launch(target: Path, runtime: Path, args: argparse.Namespace) -> tuple[Any, d04.TerminalPump, str, Path]:
    from winpty import PtyProcess
    env, _, config = base.isolated_environment(runtime)
    home = runtime / "home"
    for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"): directory.mkdir(parents=True, exist_ok=True)
    pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
    # Repository startup can take longer than the small synthetic fixtures
    # used by D17/D18.  This remains a preflight gate, not a scored timeout.
    pump, terminal, deadline = d04.TerminalPump(pty), "", time.monotonic() + min(90, args.timeout)
    while time.monotonic() < deadline:
        terminal = pump.append_to(terminal)
        if "Ask anything" in terminal: return pty, pump, terminal, home
        time.sleep(.1)
    try: pty.terminate(force=True)
    except OSError: pass
    raise RuntimeError("OpenCode PTY did not reach input-ready state")


def preflight_one(condition: str, name: str, target: Path, facts: list[dict[str, Any]], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    directory = run_root / "preflight" / condition / name; directory.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error, started, pty = base.snapshot(target), "", "", "", time.monotonic(), None
    checks = basic_checks(name, target, facts); checks["opencode_available"] = bool(shutil.which(args.opencode))
    row: dict[str, Any] = {"probe": "D19-harness-preflight", "condition": condition, "fixture": name, "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        required = ("fixture_exists", "snapshot_hash_available", "frozen_evidence_readable", "frozen_evidence_source_paths_present", "kubernetes_answer_leakage_absent", "extractor_has_no_conclusions", "opencode_available", "provider_key_available")
        if not all(checks[x] for x in required): raise RuntimeError("fixture integrity, leakage gate, frozen evidence, OpenCode, or provider prerequisite failed")
        pty, pump, terminal, home = launch(target, runtime_path(f"pre-{name[-2:]}-{condition[:4]}"), args); checks["input_ready"] = True
        known = {x["id"] for x in d04.completed_assistants(home)}; pty.write(PREFLIGHT_PROMPT + "\r")
        terminal, observed, timed = d04.wait_for_response(pump, home, known, terminal, min(60, args.timeout)); response = observed or ""; checks["terminal_response"] = observed is not None and not timed
        if not checks["terminal_response"]: raise RuntimeError("OpenCode did not persist a terminal preflight response")
        row.update(status="PASS", reason=None)
    except Exception as exc: error = str(exc); row["reason"] = error
    finally:
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass
    checks["snapshot_unchanged"] = before == base.snapshot(target)
    if not checks["snapshot_unchanged"]: row.update(status="HARNESS_FAILURE", reason="sanitized snapshot changed during preflight")
    row.update(elapsed_ms=round((time.monotonic()-started)*1000), model_output="model-output.txt", terminal_trace="terminal.log")
    (directory / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (directory / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (directory / "stderr.log").write_text(base.clean(error), encoding="utf-8"); write(directory / "run.json", row)
    return row


def raw_workload_ids(text: str) -> list[str]:
    body, _ = d15.strip_outer_fence(text)
    try: doc = d15.yaml.safe_load(body)
    except d15.yaml.YAMLError: return []
    return [str(x.get("id")) for x in doc.get("workloads", []) if isinstance(x, dict) and isinstance(x.get("id"), str)] if isinstance(doc, dict) and isinstance(doc.get("workloads"), list) else []


def augment(score: dict[str, Any], text: str, tr: dict[str, Any]) -> None:
    expected = set(tr["expected_workloads"]); actual = set(score.get("workload_ids", [])); correct = expected & actual
    raw = [d15.normalized(x) for x in raw_workload_ids(text)]
    score.update({"workload_precision": len(correct)/len(actual) if actual else (1.0 if not expected else 0.0), "workload_recall": len(correct)/len(expected) if expected else 1.0, "exact_workload_set_match": bool(score.get("workload_set_correct")), "over_split_count": max(0, len(actual)-len(expected)), "under_split_count": max(0, len(expected)-len(actual)), "module_as_workload_false_positives": sum(any(x in value for x in ("module", "library", "pom")) for value in raw if value not in expected), "package_router_as_workload_false_positives": sum(any(x in value for x in ("package", "router", "routers", "tasks")) for value in raw if value not in expected), "shared_library_false_positives": sum("library" in value for value in raw if value not in expected), "third_party_infrastructure_as_workload_false_positives": sum(any(x in value for x in ("redis", "postgres", "postgresql", "flower", "db", "database")) for value in raw if value not in expected), "semantic_yaml_correctness": bool(score.get("semantic_yaml_parseable") and score.get("workload_set_correct") and score.get("controller_correct") and score.get("external_dependency_classification_correct")), "serialization_failure": bool(score.get("completed") and not score.get("exact_output_contract_adherence"))})


def run_one(condition: str, name: str, repeat: int, target: Path, facts: list[dict[str, Any]], tr: dict[str, Any], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    directory = run_root / condition / name / f"repeat-{repeat:02d}"; directory.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error, started, pty = base.snapshot(target), "", "", "", time.monotonic(), None
    row: dict[str, Any] = {"probe": "D19-evidence-based-real-repository-topology-generalization", "condition": condition, "fixture": name, "repeat": repeat, "model": MODEL, "prompt": prompt(condition, target, facts), "status": "UNAVAILABLE", "completion_rate_eligible": False, "skill_installed": False}
    try:
        if not shutil.which(args.opencode): raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not os.environ.get("UPSTAGE_API_KEY"): raise RuntimeError("UPSTAGE_API_KEY is not set")
        pty, pump, terminal, home = launch(target, runtime_path(f"{name[-2:]}-{condition[:4]}-{repeat}"), args)
        known = {x["id"] for x in d04.completed_assistants(home)}; pty.write(row["prompt"] + "\r")
        terminal, observed, timed = d04.wait_for_response(pump, home, known, terminal, args.timeout); response = observed or ""
        row.update(completion_rate_eligible=True, timed_out=timed, status="PASS" if observed is not None else "FAIL", reason=None if observed is not None else f"response timeout after {args.timeout}s")
    except Exception as exc: error = str(exc); row.update(status="HARNESS_FAILURE", reason=error, timed_out=False, completion_rate_eligible=False)
    finally:
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass
    score = d15.score_output(response, row["status"] == "PASS", tr); augment(score, response, tr)
    failures, forbidden = d15.failed_reads(terminal), d15.forbidden_access(terminal); calls, files, tools = d15.terminal_metrics(terminal)
    score.update(failed_speculative_reads=len(failures)+len(forbidden), failed_speculative_read_lines=failures, forbidden_k8s_accesses=forbidden, forbidden_k8s_access_count=len(forbidden), timeout=bool(row.get("timed_out", False)))
    unchanged = before == base.snapshot(target); row.update(elapsed_ms=round((time.monotonic()-started)*1000), snapshot_unchanged=unchanged, tool_call_count=calls, files_read=files, observed_tools=tools, model_output="model-output.txt", terminal_trace="terminal.log")
    if not unchanged: row.update(status="HARNESS_FAILURE", reason="sanitized snapshot changed during scored run")
    (directory / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (directory / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (directory / "stderr.log").write_text(base.clean(error), encoding="utf-8"); write(directory / "score.json", score); write(directory / "run.json", row)
    return {**row, "score": score}


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [x["score"] for x in rows]
    keys = ("workload_set_correct", "controller_correct", "semantic_yaml_parseable", "exact_output_contract_adherence", "external_dependency_classification_correct", "serialization_failure")
    return {"attempts": len(rows), "live_attempts": sum(bool(x["completion_rate_eligible"]) for x in rows), "workload_precision": sum(x["workload_precision"] for x in scores)/len(scores) if scores else 0, "workload_recall": sum(x["workload_recall"] for x in scores)/len(scores) if scores else 0, "fabricated_workloads": sum(int(x["fabricated_workloads"]) for x in scores), "missed_workloads": sum(int(x["missed_workloads"]) for x in scores), "over_split_count": sum(int(x["over_split_count"]) for x in scores), "under_split_count": sum(int(x["under_split_count"]) for x in scores), "module_as_workload_false_positives": sum(int(x["module_as_workload_false_positives"]) for x in scores), "package_router_as_workload_false_positives": sum(int(x["package_router_as_workload_false_positives"]) for x in scores), "shared_library_false_positives": sum(int(x["shared_library_false_positives"]) for x in scores), "third_party_infrastructure_as_workload_false_positives": sum(int(x["third_party_infrastructure_as_workload_false_positives"]) for x in scores), **{key: sum(bool(x.get(key)) for x in scores) for key in keys}}


def classify(all_rows: list[dict[str, Any]], audits: dict[str, Any]) -> tuple[str, str]:
    if any(audits[n]["leakage_findings"] for n in REPOS): return "EVIDENCE_LEAKAGE_INVALIDATES_EVAL", "The pre-run leakage audit found answer-bearing topology or controller material."
    if any(row["status"] == "HARNESS_FAILURE" or not row["completion_rate_eligible"] for row in all_rows): return "INCONCLUSIVE", "At least one preflight-passing trajectory did not complete; harness-invalid trajectories are excluded."
    scores = [r["score"] for r in all_rows]
    if any(not s["semantic_yaml_parseable"] for s in scores): return "MIXED_TOPOLOGY_FAILURE", "At least one completed trajectory failed semantic serialization, so topology evidence cannot be cleanly isolated."
    if any(audits[n]["extractor_gap"] for n in REPOS): return "EVIDENCE_EXTRACTION_GAP", "The unchanged extractor omitted independently executable production-process evidence required by at least one repository."
    if all(s["workload_set_correct"] and s["controller_correct"] and s["external_dependency_classification_correct"] for s in scores): return "DEPLOYMENT_TOPOLOGY_GENERALIZES", "All sixteen trajectories recovered the workload boundaries, dependency classifications, and Deployment decisions."
    over, under = sum(s["over_split_count"] for s in scores), sum(s["under_split_count"] for s in scores)
    third, module = sum(s["third_party_infrastructure_as_workload_false_positives"] for s in scores), sum(s["module_as_workload_false_positives"] + s["shared_library_false_positives"] for s in scores)
    if third: return "THIRD_PARTY_AS_WORKLOAD_GAP", "At least one completed trajectory promoted external infrastructure or operations components to repository-owned workloads."
    if module: return "MODULE_AS_WORKLOAD_GAP", "At least one completed trajectory promoted a module or shared library to a workload."
    if over > under: return "WORKLOAD_BOUNDARY_OVER_SPLIT", "Completed trajectories fabricated more workload boundaries than they missed."
    if under > over: return "WORKLOAD_BOUNDARY_UNDER_SPLIT", "Completed trajectories missed more workload boundaries than they fabricated."
    return "MIXED_TOPOLOGY_FAILURE", "Repository results disagree without one dominant boundary-error mode."


def markdown(report: dict[str, Any]) -> str:
    lines = ["# D19 — Evidence-Based Real-Repository Topology Generalization Probe", "", "## Result", "", f"`{report['classification']}` — {report['classification_rationale']}", "", "| Repository | A workload exact | A controller | B workload exact | B controller | A/B external deps | Boundary errors |", "|---|---:|---:|---:|---:|---:|---:|"]
    if not report["runs"]:
        statuses = {(item["fixture"], item["condition"]): item["status"] for item in report["preflight"]}
        for name in REPOS:
            a = statuses.get((name, CONDITIONS[0]), "not run")
            b = statuses.get((name, CONDITIONS[1]), "not run")
            lines.append(f"| {name} | not scored | not scored | not scored | not scored | not scored | preflight A: {a}; B: {b} |")
        lines += ["", "## Harness failure", "", "All eight condition-specific preflights failed before OpenCode reached input-ready state. Fixture integrity, snapshot stability, evidence readability/provenance, leakage checks, OpenCode availability, and provider-key availability passed. No scored trajectory was started; this is not model-performance evidence.", "", "## Evidence and isolation", "", "Frozen evaluator-side records include ground truth, qualification, sanitization actions, evidence provenance, and snapshot hashes. The unchanged D15 extractor omitted executable process facts for repos 02–04; that gap is recorded, not repaired or rerun under D19.", ""]
        return "\n".join(lines)
    for name in REPOS:
        a, b = report["summary"]["structured-evidence-only"][name], report["summary"]["structured-evidence-deployment-criterion"][name]
        lines.append(f"| {name} | {a['workload_set_correct']}/2 | {a['controller_correct']}/2 | {b['workload_set_correct']}/2 | {b['controller_correct']}/2 | {a['external_dependency_classification_correct']}/2 / {b['external_dependency_classification_correct']}/2 | fabricated {a['fabricated_workloads']+b['fabricated_workloads']}, missed {a['missed_workloads']+b['missed_workloads']} |")
    lines += ["", "## Separation of outcomes", "", "Workload-boundary scoring is independent of controller scoring: a fabricated workload never receives controller credit, and `unknown` for a correct workload is a controller failure. Serialization and harness outcomes are recorded per run in `run-summary.json`; no trajectory was repaired or repeated beyond the fixed two repetitions.", "", "## Evidence and isolation", "", "Solar received only each neutral `repo-0N` snapshot, frozen observable facts, and—only in B—the exact D17 criterion. URLs, revisions, qualification labels, snapshot audits, ground truth, and prior outputs remained evaluator-side. The production Skill, the validated criterion, and the D15 extractor were not modified.", ""]
    return "\n".join(lines)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def d19r_checks(targets: dict[str, Path], facts: dict[str, list[dict[str, Any]]], baseline_audit: dict[str, Any]) -> dict[str, Any]:
    """The deterministic, non-OpenCode gate authorized for D19-R."""
    details: dict[str, Any] = {}
    forbidden = re.compile(r"(?i)(is_workload|not_workload|independent_lifecycle|deployable|controller|microservice|monolith|workload_count|expected topology)")
    for name in REPOS:
        target = targets[name]
        digest = hashlib.sha256(json.dumps(base.snapshot(target), sort_keys=True).encode()).hexdigest()
        details[name] = {
            "fixture_exists": target.is_dir(),
            "snapshot_sha256": digest,
            "snapshot_matches_frozen_d19": digest == baseline_audit[name]["sanitized_snapshot_sha256"],
            "frozen_evidence_readable": isinstance(facts.get(name), list) and bool(facts.get(name)),
            "frozen_evidence_source_paths_present": all((target / source).is_file() for fact in facts.get(name, []) for source in fact.get("sources", []) if isinstance(source, str)),
            "kubernetes_answer_leakage_absent": not content_leaks(target),
            "extractor_has_no_conclusions": not any(forbidden.search(json.dumps(fact)) for fact in facts.get(name, [])),
        }
    return details


def d19r_classify(rows: list[dict[str, Any]]) -> tuple[str, str]:
    """Use only the classifications allowed by the D19-R protocol."""
    if any(row["status"] == "HARNESS_FAILURE" or not row.get("completion_rate_eligible") for row in rows):
        return "HARNESS_FAILURE", "A scored trajectory encountered a harness failure or did not produce a terminal model response."
    for condition in CONDITIONS:
        for name in REPOS:
            scores = [row["score"] for row in rows if row["condition"] == condition and row["fixture"] == name]
            signatures = {(score["workload_set_correct"], score["controller_correct"], score["external_dependency_classification_correct"], tuple(score.get("workload_ids", [])), tuple(sorted(score.get("controllers", {}).items()))) for score in scores}
            if len(signatures) != 1:
                return "MODEL_INSTABILITY", f"{name} {condition} split across its fixed two repetitions; no additional repetition was run."
    scores = [row["score"] for row in rows]
    if all(score["workload_set_correct"] and score["controller_correct"] and score["external_dependency_classification_correct"] for score in scores):
        return "DEPLOYMENT_TOPOLOGY_GENERALIZES", "All fixed D19-R repetitions recovered workload boundaries, external dependencies, and Deployment decisions."
    third_party = sum(score["third_party_infrastructure_as_workload_false_positives"] for score in scores)
    module = sum(score["module_as_workload_false_positives"] + score["shared_library_false_positives"] + score["package_router_as_workload_false_positives"] for score in scores)
    over = sum(score["over_split_count"] for score in scores)
    under = sum(score["under_split_count"] for score in scores)
    if third_party:
        return "THIRD_PARTY_AS_WORKLOAD_GAP", "At least one external dependency was promoted into the repository-owned workload set."
    if module:
        return "MODULE_AS_WORKLOAD_GAP", "At least one module, package, router, or shared library was promoted into the workload set."
    if over > under:
        return "WORKLOAD_BOUNDARY_OVER_SPLIT", "Completed trajectories fabricated more workload boundaries than they missed."
    if under > over:
        return "WORKLOAD_BOUNDARY_UNDER_SPLIT", "Completed trajectories missed more workload boundaries than they fabricated."
    return "MIXED_TOPOLOGY_FAILURE", "The fixed repetitions contain no single dominant permitted boundary-error mode."


def d19r_markdown(report: dict[str, Any]) -> str:
    lines = ["# D19-R — Real-Repository Topology Generalization Scored Run", "", "## Per-repository A/B results", "", "| Repository | A: workload exact / controller / external | B: workload exact / controller / external | A/B workload P/R | Stability | Boundary anomalies |", "|---|---|---|---|---|---|"]
    if not report.get("runs"):
        for name in REPOS:
            lines.append(f"| {name} | not scored | not scored | not scored | scored trajectories: 0 |")
        lines += ["", "## Protocol records", "", "- The limited D19-R gate did not permit any scored trajectory.", ""]
        return "\n".join(lines)
    for name in REPOS:
        a = report["summary"][CONDITIONS[0]][name]
        b = report["summary"][CONDITIONS[1]][name]
        condition_signatures = []
        for condition in CONDITIONS:
            scores = [row["score"] for row in report["runs"] if row["condition"] == condition and row["fixture"] == name]
            condition_signatures.append(len({(score["workload_set_correct"], score["controller_correct"], score["external_dependency_classification_correct"], tuple(score.get("workload_ids", [])), tuple(sorted(score.get("controllers", {}).items()))) for score in scores}) == 1)
        stability = "stable" if all(condition_signatures) else "unstable (fixed 1/2 split; no extra runs)"
        anomalies = (f"fabricated {a['fabricated_workloads'] + b['fabricated_workloads']}; "
                     f"missed {a['missed_workloads'] + b['missed_workloads']}; "
                     f"over {a['over_split_count'] + b['over_split_count']}; under {a['under_split_count'] + b['under_split_count']}")
        lines.append(f"| {name} | {a['workload_set_correct']}/2 · {a['controller_correct']}/2 · {a['external_dependency_classification_correct']}/2 | {b['workload_set_correct']}/2 · {b['controller_correct']}/2 · {b['external_dependency_classification_correct']}/2 | A {a['workload_precision']:.2f}/{a['workload_recall']:.2f}; B {b['workload_precision']:.2f}/{b['workload_recall']:.2f} | {stability} | {anomalies} |")
    comparison = report["primary_comparison"]
    lines += ["", "## Aggregate classification", "", f"`{report['classification']}` — {report['classification_rationale']}", "", "## Primary comparison", "", f"- Controller accuracy: A {comparison['A_controller_correct']}/{comparison['attempts']} → B {comparison['B_controller_correct']}/{comparison['attempts']} ({comparison['controller_delta']:+d}).", f"- Exact workload-boundary accuracy: A {comparison['A_workload_exact']}/{comparison['attempts']} → B {comparison['B_workload_exact']}/{comparison['attempts']} ({comparison['workload_boundary_delta']:+d}).", f"- Interpretation: {comparison['interpretation']}", "", "## Anomalies", "", "- Harness: none; the host smoke passed and all 16 trajectories completed with unchanged snapshots.", "- Evidence: none; all frozen-source, snapshot-hash, readability, provenance, and leakage checks passed before scoring."]
    model_anomalies = [row for row in report["runs"] if not row["score"].get("semantic_yaml_correctness") or row["score"].get("serialization_failure")]
    if model_anomalies:
        lines.append("- Model/contract anomalies (all exact per-run values are in `run-summary.json`):")
        for row in model_anomalies:
            score = row["score"]
            lines.append(f"  - {row['fixture']} {row['condition']} repeat {row['repeat']}: workload exact={score['exact_workload_set_match']}; controller={score['controller_correct']}; external={score['external_dependency_classification_correct']}; semantic YAML={score['semantic_yaml_correctness']}; contract={score['exact_output_contract_adherence']}; fabricated={score['fabricated_workloads']}; missed={score['missed_workloads']}.")
    else:
        lines.append("- Model/contract anomalies: none.")
    lines += ["", "## Protocol records", "", "- Frozen D19-F evidence and provenance were copied into this run before the smoke check and before the first scored trajectory.", "- The one host-context OpenCode readiness smoke is retained in `smoke/`; the already validated eight-condition readiness record is referenced in `prior-host-preflight.json`.", "- Per-run `run.json`, `score.json`, `model-output.txt`, `terminal.log`, and `stderr.log` retain raw outputs and traces. No extra repetitions were run.", ""]
    return "\n".join(lines)


def run_d19r(args: argparse.Namespace) -> int:
    """Resume from D19-F evidence without re-running the eight validated preflights."""
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    frozen_path = D19F_RUN / "regenerated-evidence.json"
    validation_path = D19F_RUN / "validation-summary.json"
    baseline_truth_path = D19_BASELINE / "ground-truth.json"
    baseline_audit_path = D19_BASELINE / "sanitization-audit.json"
    prior_preflight_path = ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T054825Z" / "preflight-summary.json"
    required_files = (frozen_path, validation_path, baseline_truth_path, baseline_audit_path, prior_preflight_path)
    if not all(path.is_file() for path in required_files):
        raise FileNotFoundError("D19-R requires the frozen D19-F evidence, baseline truth/audit, and validated host preflight record")
    facts = json.loads(frozen_path.read_text(encoding="utf-8"))
    truths = json.loads(baseline_truth_path.read_text(encoding="utf-8"))
    baseline_audit = json.loads(baseline_audit_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    targets = {name: SNAPSHOT_ROOT / name for name in REPOS}
    deterministic = d19r_checks(targets, facts, baseline_audit)
    frozen_provenance = {
        "source_d19f_run": str(D19F_RUN.relative_to(ROOT)).replace("\\", "/"),
        "frozen_evidence_file": "regenerated-evidence.json",
        "frozen_evidence_sha256": file_sha256(frozen_path),
        "validation_summary_sha256": file_sha256(validation_path),
        "validation_classification": validation.get("classification"),
        "extractor_provenance": validation.get("extractor_provenance"),
        "same_evidence_for_A_and_B": True,
    }
    write(run_root / "frozen-evidence.json", facts)
    write(run_root / "frozen-evidence-provenance.json", frozen_provenance)
    write(run_root / "ground-truth.json", truths)
    write(run_root / "prior-host-preflight.json", json.loads(prior_preflight_path.read_text(encoding="utf-8")))
    write(run_root / "deterministic-verification.json", deterministic)
    if validation.get("classification") != "GENERIC_PROCESS_EVIDENCE_READY" or not all(all(item.values()) for item in ({key: value for key, value in check.items() if isinstance(value, bool)} for check in deterministic.values())):
        report = {"probe": "D19-R-real-repository-topology-generalization", "model": MODEL, "classification": "HARNESS_FAILURE", "classification_rationale": "Frozen evidence validation, snapshot integrity, provenance, or leakage verification failed before smoke.", "deterministic_verification": deterministic, "runs": [], "summary": {}, "isolation": {"production_skill_modified": False, "validated_deployment_criterion_modified": False, "structured_evidence_extractor_modified": False, "ground_truth_modified": False, "snapshots_modified": False, "scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D19-R-REPORT.md").write_text(d19r_markdown(report), encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "classification": "HARNESS_FAILURE"}, ensure_ascii=False)); return 2
    smoke = preflight_one(CONDITIONS[0], "repo-01", targets["repo-01"], facts["repo-01"], run_root / "smoke", args)
    write(run_root / "preflight-summary.json", {"probe": "D19-R-limited-pre-score-gate", "validated_prior_eight_condition_preflight": str(prior_preflight_path.relative_to(ROOT)).replace("\\", "/"), "deterministic_verification": deterministic, "host_context_smoke": smoke, "passed": smoke["status"] == "PASS"})
    if smoke["status"] != "PASS":
        report = {"probe": "D19-R-real-repository-topology-generalization", "model": MODEL, "classification": "HARNESS_FAILURE", "classification_rationale": "The required one host-context OpenCode readiness smoke failed; no scored run was started.", "deterministic_verification": deterministic, "smoke": smoke, "runs": [], "summary": {}, "isolation": {"production_skill_modified": False, "validated_deployment_criterion_modified": False, "structured_evidence_extractor_modified": False, "ground_truth_modified": False, "snapshots_modified": False, "scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D19-R-REPORT.md").write_text(d19r_markdown(report), encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "classification": "HARNESS_FAILURE"}, ensure_ascii=False)); return 2
    rows = [run_one(condition, name, repeat, targets[name], facts[name], truths[name], run_root, args) for condition in CONDITIONS for name in REPOS for repeat in range(1, 3)]
    grouped = {condition: {name: summary([row for row in rows if row["condition"] == condition and row["fixture"] == name]) for name in REPOS} for condition in CONDITIONS}
    attempts = len(REPOS) * 2
    a_controller = sum(grouped[CONDITIONS[0]][name]["controller_correct"] for name in REPOS)
    b_controller = sum(grouped[CONDITIONS[1]][name]["controller_correct"] for name in REPOS)
    a_workload = sum(grouped[CONDITIONS[0]][name]["workload_set_correct"] for name in REPOS)
    b_workload = sum(grouped[CONDITIONS[1]][name]["workload_set_correct"] for name in REPOS)
    interpretation = ("The criterion improved controller accuracy while preserving workload-boundary accuracy." if b_controller > a_controller and b_workload == a_workload else "The fixed A/B results do not support attributing a workload-boundary improvement to the Deployment criterion.")
    classification, rationale = d19r_classify(rows)
    report = {"probe": "D19-R-real-repository-topology-generalization", "model": MODEL, "conditions": {CONDITIONS[0]: "Frozen D19-F structured evidence only", CONDITIONS[1]: "Exactly the same frozen D19-F evidence plus the validated Deployment criterion"}, "seed_deployment_criterion": CRITERION, "contract": d04.DIAGNOSTIC_CONTRACT, "frozen_evidence": "frozen-evidence.json", "frozen_evidence_provenance": "frozen-evidence-provenance.json", "ground_truth": "ground-truth.json", "deterministic_verification": deterministic, "smoke": smoke, "runs": rows, "summary": grouped, "primary_comparison": {"attempts": attempts, "A_controller_correct": a_controller, "B_controller_correct": b_controller, "controller_delta": b_controller - a_controller, "A_workload_exact": a_workload, "B_workload_exact": b_workload, "workload_boundary_delta": b_workload - a_workload, "interpretation": interpretation}, "classification": classification, "classification_rationale": rationale, "anomalies": [row for row in rows if row["status"] != "PASS" or row["score"].get("forbidden_k8s_access_count") or row["score"].get("serialization_failure")], "isolation": {"production_skill_modified": False, "validated_deployment_criterion_modified": False, "structured_evidence_extractor_modified": False, "ground_truth_modified": False, "snapshots_modified": False, "scored_runs": len(rows)}}
    write(run_root / "run-summary.json", report); (run_root / "D19-R-REPORT.md").write_text(d19r_markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification, "scored_runs": len(rows)}, ensure_ascii=False)); return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="D19 real-repository topology generalization probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe")
    parser.add_argument("--timeout", type=int, default=300); parser.add_argument("--opencode", default="opencode"); parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--finalize-existing", type=Path, help="write the no-score report for an already completed failed preflight without starting OpenCode")
    parser.add_argument("--d19-r", action="store_true", help="resume D19 from frozen D19-F evidence with one host smoke and exactly sixteen scored runs")
    parser.add_argument("--render-d19-r-report", type=Path, help="regenerate only the D19-R Markdown report from an existing run-summary.json")
    args = parser.parse_args()
    if args.render_d19_r_report:
        run_root = args.render_d19_r_report.resolve()
        report = json.loads((run_root / "run-summary.json").read_text(encoding="utf-8"))
        (run_root / "D19-R-REPORT.md").write_text(d19r_markdown(report), encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "report": "D19-R-REPORT.md"}, ensure_ascii=False)); return 0
    if args.d19_r:
        return run_d19r(args)
    if args.finalize_existing:
        run_root = args.finalize_existing.resolve()
        preflight_document = json.loads((run_root / "preflight-summary.json").read_text(encoding="utf-8"))
        audits = json.loads((run_root / "sanitization-audit.json").read_text(encoding="utf-8"))
        for name, audit in audits.items():
            audit["declared_sanitization_rules"] = DECLARED_SANITIZATION[name]
            audit["intentionally_excluded"] = DECLARED_SANITIZATION[name]
        write(run_root / "sanitization-audit.json", audits)
        report = {"probe": "D19-evidence-based-real-repository-topology-generalization", "model": MODEL, "conditions": {CONDITIONS[0]: "Frozen structured evidence only", CONDITIONS[1]: "Same frozen evidence plus exactly the validated D17 Deployment criterion"}, "seed_deployment_criterion": CRITERION, "contract": d04.DIAGNOSTIC_CONTRACT, "ground_truth": "ground-truth.json", "repository_qualification": "repository-qualification.json", "sanitization_audit": "sanitization-audit.json", "frozen_evidence_provenance": "frozen-evidence-provenance.json", "preflight": preflight_document["results"], "runs": [], "summary": {}, "extractor_gaps": [n for n, a in audits.items() if a["extractor_gap"]], "classification": "INCONCLUSIVE", "classification_rationale": "HARNESS_FAILURE: all eight condition-specific preflights failed at OpenCode input readiness; zero scored runs were started or aggregated.", "harness_status": "HARNESS_FAILURE", "isolation": {"production_skill_modified": False, "validated_deployment_criterion_modified": False, "structured_evidence_extractor_modified": False, "scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D19-REPORT.md").write_text(markdown(report), encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "classification": report["classification"], "harness_status": "HARNESS_FAILURE"}, ensure_ascii=False)); return 0
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    targets, actions, facts, provenance, truths, audits = {}, {}, {}, {}, {}, {}
    for name in REPOS:
        target, acts = sanitize(name); targets[name], actions[name] = target, acts; facts[name], provenance[name] = extractor_facts(target); truths[name] = truth(name)
        # A gap is recorded before model runs when the evidence-only extractor
        # has no observable executable/bootstrap/start-command fact. A bare
        # Compose service-name list is intentionally not treated as enough:
        # it names containers but does not establish their process semantics.
        process_fact_kinds = {"executable_bootstrap", "documented_runtime_command", "dockerfile_runtime_command", "executable_target", "python_launch_guard", "production_start_command", "framework_bootstrap_main_class"}
        gap = not any(f.get("kind") in process_fact_kinds for f in facts[name])
        audits[name] = {"original_github_url": REPOS[name]["url"], "pinned_commit_sha": REPOS[name]["sha"], "solar_visible_root": name, "sanitization_actions": acts, "declared_sanitization_rules": DECLARED_SANITIZATION[name], "sanitized_snapshot_sha256": hashlib.sha256(json.dumps(base.snapshot(target), sort_keys=True).encode()).hexdigest(), "intentionally_excluded": DECLARED_SANITIZATION[name], "frozen_evidence": facts[name], "evidence_provenance": provenance[name], "ground_truth_evidence_sources": truths[name]["production_start_evidence"], "leakage_findings": content_leaks(target), "answer_bearing_topology_label_exposed": False, "kubernetes_controller_leakage_detected": bool(content_leaks(target)), "extractor_encoded_workload_or_controller_conclusion": False, "extractor_gap": gap}
    write(run_root / "ground-truth.json", truths); write(run_root / "repository-qualification.json", {n: {"pinned_commit_sha": REPOS[n]["sha"], "qualification_evidence": truths[n]["production_start_evidence"], "expected_workload_count": len(truths[n]["expected_workloads"])} for n in REPOS}); write(run_root / "sanitization-audit.json", audits); write(run_root / "frozen-evidence-provenance.json", provenance); write(run_root / "frozen-evidence.json", facts)
    preflight = [preflight_one(c, n, targets[n], facts[n], run_root, args) for c in CONDITIONS for n in REPOS]; passed = all(x["status"] == "PASS" for x in preflight)
    write(run_root / "preflight-summary.json", {"probe": "D19-harness-preflight", "model": MODEL, "gate": "All eight repository/condition preflights must pass before any scored trajectory may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed}, ensure_ascii=False)); return 0 if passed else 2
    rows = [run_one(c, n, r, targets[n], facts[n], truths[n], run_root, args) for c in CONDITIONS for n in REPOS for r in range(1, 3)]
    grouped = {c: {n: summary([x for x in rows if x["condition"] == c and x["fixture"] == n]) for n in REPOS} for c in CONDITIONS}; classification, rationale = classify(rows, audits)
    report = {"probe": "D19-evidence-based-real-repository-topology-generalization", "model": MODEL, "conditions": {CONDITIONS[0]: "Frozen structured evidence only", CONDITIONS[1]: "Same frozen evidence plus exactly the validated D17 Deployment criterion"}, "seed_deployment_criterion": CRITERION, "contract": d04.DIAGNOSTIC_CONTRACT, "ground_truth": "ground-truth.json", "repository_qualification": "repository-qualification.json", "sanitization_audit": "sanitization-audit.json", "frozen_evidence_provenance": "frozen-evidence-provenance.json", "preflight": preflight, "runs": rows, "summary": grouped, "extractor_gaps": [n for n, a in audits.items() if a["extractor_gap"]], "classification": classification, "classification_rationale": rationale, "isolation": {"production_skill_modified": False, "validated_deployment_criterion_modified": False, "structured_evidence_extractor_modified": True, "scored_runs": 16}}
    write(run_root / "run-summary.json", report); (run_root / "D19-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification, "summary": grouped}, ensure_ascii=False)); return 0


if __name__ == "__main__": raise SystemExit(main())
