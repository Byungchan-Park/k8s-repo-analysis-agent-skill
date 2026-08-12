#!/usr/bin/env python3
"""D13: test structured repository evidence versus controller-selection rules.

The deterministic extractor records only observable repository facts with
source paths.  It deliberately makes no workload, boundary, or controller
conclusion.  Every condition receives the unchanged Minimal Boundary Skill;
only condition C receives the five requested controller-selection semantics.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d11_minimal_exploration_policy_probe as harness
import run_d12_deterministic_evidence_discovery_probe as d12


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "single-java-monolith"
MODEL = "upstage/solar-pro2"
CONDITIONS = ("d12-control", "structured-evidence", "structured-evidence-controller-rules")
PREFLIGHT_PROMPT = "This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. Return one short acknowledgement and then stop."
CONTROLLER_RULES = """Use only these controller-selection semantics:

- long-running stateless service -> Deployment
- finite one-shot process -> Job
- scheduled process -> CronJob
- stable identity / ordered stateful replicas genuinely required -> StatefulSet
- one copy per node -> DaemonSet
- insufficient evidence -> unknown
"""


def fact(kind: str, value: str, *sources: str) -> dict[str, Any]:
    return {"kind": kind, "value": value, "sources": list(sources)}


def structured_evidence_for(target: Path) -> list[dict[str, Any]]:
    """Mechanically extract compact, non-Kubernetes facts from D12 candidates."""
    files = {item["path"]: target / item["path"] for item in d12.inventory_for(target)}
    evidence: list[dict[str, Any]] = []

    readme = files.get("README.md")
    if readme and readme.is_file():
        text = readme.read_text(encoding="utf-8")
        command = re.search(r"(?im)^\s*Production command:\s*`?([^`\r\n]+)", text)
        if command:
            evidence.append(fact("production_start_command", command.group(1).strip(), "README.md"))
        external = re.search(r"(?im)connects to the externally managed\s+(.+?)\s+service at\s+`?([A-Z][A-Z0-9_]*)`?", text)
        if external:
            evidence.append(fact("runtime_configuration", f"{external.group(2)} configures connection to externally managed {external.group(1).strip()}", "README.md"))
            evidence.append(fact("persistence_state_signal", f"external {external.group(1).strip()} service", "README.md"))

    pom = files.get("pom.xml")
    if pom and pom.is_file():
        try:
            root = ET.fromstring(pom.read_text(encoding="utf-8"))
            artifact = (root.findtext("artifactId") or "").strip()
            version = (root.findtext("version") or "").strip()
            main = (root.findtext(".//manifestEntries/Main-Class") or "").strip()
            plugin = root.find(".//plugin/artifactId")
            packaging = "JAR via maven-jar-plugin" if plugin is not None and plugin.text == "maven-jar-plugin" else "Maven packaging"
            if artifact or version:
                evidence.append(fact("build_artifact_packaging", f"artifact {artifact}-{version}; {packaging}", "pom.xml"))
            if main:
                evidence.append(fact("framework_bootstrap_main_class", main, "pom.xml"))
        except ET.ParseError:
            pass

    for path, source in files.items():
        if not path.endswith((".java", ".kt")) or not source.is_file():
            continue
        text = source.read_text(encoding="utf-8")
        klass = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", text)
        package = re.search(r"\bpackage\s+([\w.]+)\s*;", text)
        if klass and package and re.search(r"\bstatic\s+void\s+main\s*\(", text):
            evidence.append(fact("framework_bootstrap_main_class", f"{package.group(1)}.{klass.group(1)} has static main", path))
        ports = sorted(set(re.findall(r"\b(?:port|server)\D{0,20}(\d{2,5})\b", text, flags=re.IGNORECASE)))
        if ports:
            evidence.append(fact("runtime_port", ", ".join(ports), path))

    inspected = sorted(files)
    evidence.append(fact("scheduled_or_finite_execution_signal", "none observed in deterministic evidence", *inspected))
    return evidence


def render_evidence(evidence: list[dict[str, Any]]) -> str:
    return "\n".join(f"- {item['kind']}: {item['value']} (sources: {', '.join(item['sources'])})" for item in evidence)


def prompt_for(condition: str, target: Path) -> str:
    context = f"Repository root for this run: {target}. Use repository-relative paths from this directory; do not access /workspace.\n\nUse the k8s-workload-boundaries-minimal Skill.\n\n"
    if condition == "d12-control":
        inventory = d12.inventory_for(target)
        rendered = "\n".join(f"- {item['path']} ({item['category']})" for item in inventory)
        instruction = ("Use this deterministic high-signal file inventory. It was produced mechanically from generic file roles and does not identify a workload, controller, or Kubernetes boundary. Select and read only the inventory entries needed to identify the production process; do not scan or guess other paths unless an inventory entry directly references one.\n\nInventory:\n" + rendered)
    elif condition in ("structured-evidence", "structured-evidence-controller-rules"):
        instruction = ("Use this deterministic structured repository evidence. Each item is an observable fact with source paths; the discovery step makes no Kubernetes workload, controller, or boundary conclusion. Identify the production process from these facts. Inspect only a cited source path if necessary; do not scan or guess other paths.\n\nEvidence:\n" + render_evidence(structured_evidence_for(target)))
        if condition == "structured-evidence-controller-rules":
            instruction += "\n\n" + CONTROLLER_RULES
    else:
        raise ValueError(f"unknown D13 condition: {condition}")
    return context + instruction + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def install_condition(_: str, config_dir: Path) -> dict[str, int]:
    """Copy the pre-existing Minimal Boundary Skill into each isolated runtime."""
    destination = config_dir / "skills" / "k8s-workload-boundaries-minimal"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base.EVALS / "minimal-skill", destination)
    text = (destination / "SKILL.md").read_text(encoding="utf-8")
    return {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8"))}


def preflight_one(condition: str, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = base.fixture_root(FIXTURE)
    run_dir = run_root / "preflight" / condition / FIXTURE
    run_dir.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error = base.snapshot(target), "", "", ""
    started = time.monotonic(); pty: Any | None = None
    checks = {"fixture_exists": target.is_dir(), "opencode_available": bool(shutil.which(args.opencode)), "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")), "skill_directory_accessible": False, "input_ready": False, "terminal_response": False, "fixture_unchanged": False}
    row: dict[str, Any] = {"probe": "D13-harness-preflight", "condition": condition, "fixture": FIXTURE, "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        if not checks["fixture_exists"]: raise RuntimeError(f"fixture does not exist: {target}")
        if not checks["opencode_available"]: raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not checks["provider_key_available"]: raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar preflight is unavailable")
        from winpty import PtyProcess
        runtime = ROOT / "artifacts" / "d13rt" / f"pre-{condition[:5]}-{time.time_ns()}"
        runtime.mkdir(parents=True, exist_ok=True)
        env, _, config_dir = base.isolated_environment(runtime)
        row["skill_size"] = install_condition(condition, config_dir)
        skill = config_dir / "skills" / "k8s-workload-boundaries-minimal" / "SKILL.md"
        checks["skill_directory_accessible"] = skill.is_file() and bool(skill.read_text(encoding="utf-8").strip())
        if not checks["skill_directory_accessible"]: raise RuntimeError("Minimal Boundary Skill was not installed or readable")
        home = runtime / "home"
        for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"): directory.mkdir(parents=True, exist_ok=True)
        pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
        pump = d04.TerminalPump(pty); deadline = time.monotonic() + min(30, args.timeout)
        while time.monotonic() < deadline:
            terminal = pump.append_to(terminal)
            if "Ask anything" in terminal: checks["input_ready"] = True; break
            time.sleep(0.1)
        if not checks["input_ready"]: raise RuntimeError("OpenCode PTY did not reach input-ready state")
        known = {item["id"] for item in d04.completed_assistants(home)}
        pty.write(PREFLIGHT_PROMPT + "\r")
        terminal, observed, timed_out = d04.wait_for_response(pump, home, known, terminal, min(args.timeout, 60))
        response = observed or ""; checks["terminal_response"] = observed is not None and not timed_out
        if not checks["terminal_response"]: raise RuntimeError("OpenCode did not persist a terminal preflight response")
        row.update({"status": "PASS", "reason": None})
    except Exception as exc:
        error = str(exc); row["reason"] = error
    finally:
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass
    checks["fixture_unchanged"] = before == base.snapshot(target)
    if not checks["fixture_unchanged"]: row.update({"status": "HARNESS_FAILURE", "reason": "fixture repository changed during preflight"})
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    base.json_write(run_dir / "run.json", row)
    return row


def additional_repository_reads(trace: str, target: Path) -> list[str]:
    reads = d12.existing_repository_reads(d12.observed_read_paths(trace), target)
    return list(dict.fromkeys(reads))


def run_one(condition: str, repeat: int, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    # Reuse D11's exercised PTY/first-terminal-response runner, while keeping
    # D13's prompt and isolated Minimal Skill installation local to this probe.
    original_prompt, original_install = harness.prompt_for, harness.install_condition
    try:
        harness.prompt_for, harness.install_condition = prompt_for, install_condition
        row = harness.run_one(condition, repeat, run_root, args)
    finally:
        harness.prompt_for, harness.install_condition = original_prompt, original_install
    run_dir = run_root / condition / FIXTURE / f"repeat-{repeat:02d}"
    trace = (run_dir / "terminal.log").read_text(encoding="utf-8")
    reads = additional_repository_reads(trace, base.fixture_root(FIXTURE))
    score = row["score"]
    score.update({"exact_contract_adherence": score["exact_contract"], "additional_repository_reads": reads, "additional_repository_read_count": len(reads)})
    score["qualified_run"] = bool(score["reliable_run"] and score["failed_speculative_reads"] == 0)
    base.json_write(run_dir / "score.json", score)
    row.update({"probe": "D13-structured-evidence-interpretation-probe", "skill_installed": True, "score": score})
    base.json_write(run_dir / "run.json", {key: value for key, value in row.items() if key != "score"})
    return row


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [row["score"] for row in rows]
    metrics = ("completed", "exact_contract", "workload_correct", "controller_correct", "qualified_run", "timeout")
    return {"attempts": len(rows), "live_attempts": sum(row["completion_rate_eligible"] for row in rows), "tool_calls": sum(int(row.get("tool_call_count") or 0) for row in rows), "additional_repository_reads": sum(int(score["additional_repository_read_count"]) for score in scores), "failed_reads": sum(int(score["failed_speculative_reads"]) for score in scores), **{metric: sum(bool(score.get(metric)) for score in scores) for metric in metrics}, "stable": len(rows) == 3 and all(score["qualified_run"] for score in scores)}


def decision_for(results: list[dict[str, Any]]) -> tuple[str, str]:
    grouped = {condition: [row for row in results if row["condition"] == condition] for condition in CONDITIONS}
    if any(len(rows) != 3 or any(not row["completion_rate_eligible"] for row in rows) for rows in grouped.values()):
        return "INCONCLUSIVE", "All nine preflight-passing live trajectories must start before classification."
    b, c = grouped["structured-evidence"], grouped["structured-evidence-controller-rules"]
    b_workloads = all(row["score"]["workload_correct"] and row["score"]["exact_contract"] for row in b)
    b_controllers = all(row["score"]["controller_correct"] and row["score"]["exact_contract"] for row in b)
    c_controllers = all(row["score"]["controller_correct"] and row["score"]["exact_contract"] for row in c)
    if b_workloads and b_controllers:
        return "STRUCTURED_EVIDENCE_SUFFICIENT", "Structured evidence alone produced exact, workload-correct, controller-correct results in all 3/3 B runs."
    if b_workloads and not b_controllers and c_controllers:
        return "CONTROLLER_RULES_REQUIRED", "B recovered workload selection but not controller selection in all 3/3 runs; adding only the controller rules made C controller-correct in all 3/3 runs."
    return "EVIDENCE_INTERPRETATION_UNSTABLE", "Structured-evidence conditions did not meet the required exact workload/controller outcomes across all three repetitions."


def main() -> int:
    parser = argparse.ArgumentParser(description="D13 structured evidence interpretation probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d13-structured-evidence-interpretation-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(); target = base.fixture_root(FIXTURE)
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    inventory, evidence = d12.inventory_for(target), structured_evidence_for(target)
    base.json_write(run_root / "evidence-summary.json", {"probe": "D13-structured-evidence-interpretation-probe", "fixture": FIXTURE, "generation": "deterministic extraction of observable facts from D12 inventory contents; no Kubernetes workload, boundary, or controller conclusions", "inventory": inventory, "facts": evidence})
    preflight = [preflight_one(condition, run_root, args) for condition in CONDITIONS]
    passed = all(row["status"] == "PASS" for row in preflight)
    base.json_write(run_root / "preflight-summary.json", {"probe": "D13-harness-preflight", "fixture": FIXTURE, "model": MODEL, "gate": "All conditions must pass before scored trajectories may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False)); return 0 if passed else 2
    results = [run_one(condition, repeat, run_root, args) for condition in CONDITIONS for repeat in range(1, 4)]
    decision, rationale = decision_for(results)
    report = {"probe": "D13-structured-evidence-interpretation-probe", "fixture": FIXTURE, "model": MODEL, "contract": d04.DIAGNOSTIC_CONTRACT, "minimal_boundary_skill_source": str(base.EVALS / "minimal-skill"), "controller_rules_added_only_to": "structured-evidence-controller-rules", "controller_rules": CONTROLLER_RULES, "structured_evidence": evidence, "preflight": preflight, "runs": results, "summary": {condition: summarize([row for row in results if row["condition"] == condition]) for condition in CONDITIONS}, "decision": decision, "decision_rationale": rationale}
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": report["summary"]}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
