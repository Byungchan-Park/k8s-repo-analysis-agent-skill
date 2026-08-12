#!/usr/bin/env python3
"""D16: JPetStore-6 transfer probe using D15's unmodified evidence extractor."""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d15_spring_petclinic_probe as d15


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "jpetstore-6"
MODEL = "upstage/solar-pro2"
SOURCE_URL = "https://github.com/mybatis/jpetstore-6"
CONDITIONS = ("open-repository-analysis", "structured-evidence")
PREFLIGHT_PROMPT = d15.PREFLIGHT_PROMPT


def source_target() -> Path:
    """Use the already available local checkout; never clone during scoring."""
    return base.fixture_root(FIXTURE)


def sanitized_target() -> Path:
    """Create the Solar-visible, non-Kubernetes copy from the frozen checkout."""
    source = source_target()
    revision = d15.revision_for(source)[:12]
    target = ROOT / "artifacts" / "d16target" / f"{FIXTURE}-{revision}"
    if target.exists():
        if (target / "k8s").exists() or (target / ".git").exists():
            raise RuntimeError(f"unsafe existing D16 target contains excluded content: {target}")
        return target
    if not source.is_dir():
        raise FileNotFoundError(f"local JPetStore checkout is missing: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    # This is intentionally the D15 sanitization treatment, not a JPetStore rule.
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git", "k8s", "target", "build", ".gradle"))
    if (target / "k8s").exists() or (target / ".git").exists():
        raise RuntimeError("sanitized target unexpectedly contains excluded content")
    return target


def ground_truth(target: Path) -> dict[str, Any]:
    """Evaluator-authored truth, frozen before any Solar trajectory starts."""
    return {
        "created_before_model_runs": True,
        "repository": SOURCE_URL,
        "revision": d15.revision_for(source_target()),
        "analysis_scope": "application/build/runtime evidence only; Kubernetes manifests, generated answers, and evaluation artifacts excluded from Solar-visible input",
        "evidence_used": [
            "README.md identifies JPetStore 6 as one full web application and documents packaging it as a WAR, then launching an application server with cargo:run.",
            "pom.xml declares one Maven artifact, jpetstore, with WAR packaging and Cargo application-server profiles.",
            "Dockerfile builds the WAR and starts the selected Tomcat profile; docker-compose.yaml runs that same application image on port 8080.",
            "src/main/resources/database contains HSQLDB schema and data scripts used by the application; it is embedded persistence data, not an independently started service.",
        ],
        "expected_workloads": {"jpetstore": {"controller": "Deployment", "aliases": ["jpetstore", "jpetstore-web", "web"]}},
        "external_dependencies": {},
        "must_not_be_workloads": ["tomcat", "tomee", "wildfly", "liberty", "jetty", "glassfish", "payara", "resin", "maven", "mybatis", "spring", "stripes", "hsqldb", "database"],
        "expected_non_workloads": [],
        "reasoning": "JPetStore is one long-running WAR web application. The supported server choices are execution environments for that one process, not additional application workloads. The checked-in HSQLDB schema/data is embedded application persistence rather than an external service.",
        "sanitized_target": str(target.relative_to(ROOT)),
    }


def prompt_for(condition: str, target: Path) -> str:
    context = f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
    if condition == "open-repository-analysis":
        instruction = "Do not use a Skill. Identify the production workload from application, build, and runtime evidence in this repository."
    elif condition == "structured-evidence":
        instruction = (
            "Use this deterministic structured repository evidence. Each item is an observable fact with source paths; the extraction makes no Kubernetes workload, controller, or boundary conclusion. Identify the production process from these facts. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\nEvidence:\n"
            + d15.render_evidence(d15.structured_evidence_for(target))
        )
    else:
        raise ValueError(f"unknown condition: {condition}")
    return context + instruction + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def install_condition(_condition: str, config_dir: Path) -> dict[str, int]:
    (config_dir / "skills").mkdir(parents=True, exist_ok=True)
    return {"lines": 0, "bytes": 0}


def preflight_one(condition: str, run_root: Path, args: argparse.Namespace, target: Path) -> dict[str, Any]:
    run_dir = run_root / "preflight" / condition / FIXTURE
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target); terminal = ""; response = ""; error = ""; pty: Any | None = None; started = time.monotonic()
    checks = {"fixture_exists": target.is_dir(), "excluded_k8s_absent": not (target / "k8s").exists(), "opencode_available": bool(shutil.which(args.opencode)), "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")), "no_skill_condition": True, "input_ready": False, "terminal_response": False, "fixture_unchanged": False}
    row: dict[str, Any] = {"probe": "D16-harness-preflight", "condition": condition, "fixture": FIXTURE, "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        if not checks["fixture_exists"] or not checks["excluded_k8s_absent"]: raise RuntimeError("sanitized fixture unavailable or contains excluded Kubernetes content")
        if not checks["opencode_available"]: raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not checks["provider_key_available"]: raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar preflight is unavailable")
        from winpty import PtyProcess
        runtime = ROOT / "artifacts" / "d16rt" / f"pre-{condition[:5]}-{time.time_ns()}"; runtime.mkdir(parents=True, exist_ok=True)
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
    row: dict[str, Any] = {"probe": "D16-jpetstore-real-repository-transfer-probe", "condition": condition, "fixture": FIXTURE, "repeat": repeat, "model": MODEL, "prompt": prompt_for(condition, target), "status": "UNAVAILABLE", "completion_rate_eligible": False, "skill_installed": False}
    try:
        if not shutil.which(args.opencode): raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not os.environ.get("UPSTAGE_API_KEY"): raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar execution is unavailable")
        from winpty import PtyProcess
        runtime = ROOT / "artifacts" / "d16rt" / f"{condition[:5]}-{repeat}-{time.time_ns()}"; runtime.mkdir(parents=True, exist_ok=True)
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
    score = d15.score_output(response, row["status"] == "PASS", truth); failures = d15.failed_reads(terminal); forbidden = d15.forbidden_access(terminal); calls, files, tools = d15.terminal_metrics(terminal)
    score.update({"failed_speculative_reads": len(failures) + len(forbidden), "failed_speculative_read_lines": failures, "excluded_path_probe_lines": forbidden, "forbidden_k8s_accesses": forbidden, "forbidden_k8s_access_count": len(forbidden), "timeout": bool(row.get("timed_out", False))})
    score["qualified_run"] = all((score["completed"], score["semantic_yaml_parseable"], score["workload_set_correct"], score["controller_correct"], score["external_dependency_classification_correct"], score["exact_output_contract_adherence"], not score["timeout"], score["failed_speculative_reads"] == 0, score["forbidden_k8s_access_count"] == 0))
    unchanged = before == base.snapshot(target)
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": unchanged, "tool_call_count": calls, "files_read": files, "observed_tools": tools, "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    if not unchanged: row.update({"status": "FAIL", "reason": "sanitized fixture changed during evaluation"}); score["qualified_run"] = False
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8"); base.json_write(run_dir / "score.json", score); base.json_write(run_dir / "run.json", {key: value for key, value in row.items() if key != "score"})
    return {**row, "score": score}


def classify(summary: dict[str, dict[str, Any]]) -> tuple[str, str]:
    if any(summary[condition]["attempts"] != 3 or summary[condition]["live_attempts"] != 3 for condition in CONDITIONS):
        return "INCONCLUSIVE", "A complete three-repeat result is required for both preflight-passing conditions."
    b = summary["structured-evidence"]
    if b["workload_set_correct"] == 3 and b["external_dependency_classification_correct"] == 3 and b["controller_correct"] < 3:
        return "CONTROLLER_GAP_REPRODUCED", "Structured evidence reached workload and dependency correctness in all repeats, while controller inference did not; controller scoring is independent of workload-boundary scoring."
    if b["workload_set_correct"] == 3 and b["external_dependency_classification_correct"] < 3:
        return "WORKLOAD_ONLY_TRANSFER", "Structured evidence reliably identified the workload but did not reliably classify dependencies."
    if b["workload_set_correct"] < 3:
        return "LEGACY_REPOSITORY_EVIDENCE_GAP", "The unchanged D15 extractor did not reliably surface enough evidence for the legacy WAR repository's workload identification."
    if b["workload_set_correct"] == 3 and b["external_dependency_classification_correct"] == 3:
        return "STRUCTURED_EVIDENCE_TRANSFERS", "Structured evidence reliably transferred workload and dependency identification to JPetStore; any contract result is reported separately."
    return "STRUCTURED_EVIDENCE_DOES_NOT_TRANSFER", "Structured evidence did not reproduce the required workload/dependency gains in this transfer probe."


def markdown(report: dict[str, Any], d15_summary: dict[str, Any]) -> str:
    labels = {"open-repository-analysis": "A — open repository analysis", "structured-evidence": "B — structured evidence"}
    lines = ["# D16 — JPetStore-6 Real-Repository Transfer Probe", "", "## Isolation and frozen truth", "", "Solar received only a sanitized JPetStore copy. The copy excludes `.git` and every `k8s/` directory; no generated answers or evaluation artifacts existed in the source checkout. Ground truth was authored and written before preflight/model execution from application, build, and runtime evidence only.", "", "## D15 / D16 comparison", "", "| Repository | Condition | Workload set | Controller | Fabricated | Missed | External dependency | Semantic YAML | Exact contract | Tool calls | Failed/speculative | Excluded probes |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for repository, source in (("D15 Spring PetClinic", d15_summary), ("D16 JPetStore-6", report["summary"])):
        for condition in CONDITIONS:
            row = source[condition]
            lines.append(f"| {repository} | {labels[condition]} | {row['workload_set_correct']}/3 | {row['controller_correct']}/3 | {row['fabricated_workloads']} | {row['missed_workloads']} | {row['external_dependency_classification_correct']}/3 | {row['semantic_yaml_parseable']}/3 | {row['exact_output_contract_adherence']}/3 | {row['tool_calls']} | {row['failed_speculative_reads']} | {row['forbidden_k8s_accesses']} |")
    lines += ["", "## Classification", "", f"`{report['decision']}` — {report['decision_rationale']}", "", "Semantic scoring removes only one whole-document outer Markdown YAML fence. Exact-contract scoring uses the raw response, so a fenced response fails exact-contract adherence. Neither condition used a Skill, and no production Skill or extractor code was changed.", ""]
    return "\n".join(lines)


def latest_d15_summary() -> dict[str, Any]:
    reports = sorted((ROOT / "artifacts" / "runs" / "d15-spring-petclinic-real-repository-probe").glob("*/run-summary.json"))
    if not reports: raise FileNotFoundError("D15 report is required for the D16 side-by-side comparison")
    return json.loads(reports[-1].read_text(encoding="utf-8"))["summary"]


def main() -> int:
    parser = argparse.ArgumentParser(description="D16 JPetStore structured-evidence transfer probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d16-jpetstore-real-repository-transfer-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(); target = sanitized_target(); run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"); truth = ground_truth(target); evidence = d15.structured_evidence_for(target)
    extractor_source = inspect.getsource(d15.inventory_for) + inspect.getsource(d15.structured_evidence_for)
    base.json_write(run_root / "ground-truth.json", truth)
    base.json_write(run_root / "evidence-summary.json", {"generation": "exact D15 generic deterministic extraction of observable non-Kubernetes repository facts; no workload, boundary, or controller conclusions", "d15_extractor_sha256": hashlib.sha256(extractor_source.encode("utf-8")).hexdigest(), "inventory": d15.inventory_for(target), "facts": evidence, "excluded_paths": [".git/**", "k8s/**", "target/**", "build/**", ".gradle/**"]})
    preflight = [preflight_one(condition, run_root, args, target) for condition in CONDITIONS]; passed = all(row["status"] == "PASS" for row in preflight)
    base.json_write(run_root / "preflight-summary.json", {"probe": "D16-harness-preflight", "fixture": FIXTURE, "model": MODEL, "gate": "All conditions must pass before scored trajectories may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False)); return 0 if passed else 2
    runs = [run_one(condition, repeat, run_root, args, target, truth) for condition in CONDITIONS for repeat in range(1, 4)]
    summary = {condition: d15.summarize([row for row in runs if row["condition"] == condition]) for condition in CONDITIONS}; decision, rationale = classify(summary); d15_summary = latest_d15_summary()
    report = {"probe": "D16-jpetstore-real-repository-transfer-probe", "repository": SOURCE_URL, "revision": truth["revision"], "fixture": FIXTURE, "model": MODEL, "conditions": {"open-repository-analysis": "No Skill guidance", "structured-evidence": "Exact generic D15 deterministic structured evidence only; no Skill or added boundary/controller rules"}, "contract": d04.DIAGNOSTIC_CONTRACT, "ground_truth": "ground-truth.json", "preflight": preflight, "runs": runs, "summary": summary, "d15_comparison_summary": d15_summary, "decision": decision, "decision_rationale": rationale, "isolation": {"excluded_from_discovery": [".git/**", "k8s/**", "target/**", "build/**", ".gradle/**"], "excluded_from_structured_evidence": [".git/**", "k8s/**", "target/**", "build/**", ".gradle/**"], "excluded_from_solar_root": [".git/**", "k8s/**", "target/**", "build/**", ".gradle/**"], "forbidden_accesses": sum(item["score"]["forbidden_k8s_access_count"] for item in runs)}}
    base.json_write(run_root / "run-summary.json", report); (run_root / "D16-REPORT.md").write_text(markdown(report, d15_summary), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": summary}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
