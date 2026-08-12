#!/usr/bin/env python3
"""D17: test one controller criterion against frozen D15/D16 evidence only.

This runner intentionally imports D15 only for harness/scoring helpers.  It
loads the evidence artifacts written by D15/D16 rather than invoking their
extractor, and it installs no Skill.  The only treatment difference is the
single repository-agnostic lifecycle criterion in ``SEED_CRITERION``.
"""
from __future__ import annotations

import argparse
import hashlib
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
CONDITIONS = ("structured-evidence-only", "structured-evidence-seed-deployment-criterion")
PREFLIGHT_PROMPT = d15.PREFLIGHT_PROMPT
SEED_CRITERION = (
    "If a production workload is intended to remain running as an application "
    "service, and there is no evidence that it requires finite or scheduled "
    "execution, one instance per node, stable replica identity, or ordered "
    "stateful lifecycle, classify it as a Kubernetes Deployment."
)
FIXTURES: dict[str, dict[str, Any]] = {
    "spring-petclinic": {
        "repository": "https://github.com/spring-projects/spring-petclinic",
        "revision": "88e37c15cf6fc8490b01bc3e8e2c800cec1ac272",
        "target": ROOT / "artifacts" / "d15target" / "spring-petclinic-88e37c15cf6f",
        "evidence": ROOT / "artifacts" / "runs" / "d15-spring-petclinic-real-repository-probe" / "20260812T025132Z" / "evidence-summary.json",
        "workload": "petclinic",
        "aliases": ["spring-petclinic", "pet-clinic", "PetClinicApplication"],
        "must_not_be_workloads": ["mysql", "postgres", "postgresql", "h2", "owner", "pet", "vet", "model", "system"],
        "excluded_paths": ["k8s/**"],
    },
    "jpetstore-6": {
        "repository": "https://github.com/mybatis/jpetstore-6",
        "revision": "3ebd25fd04f1",
        "target": ROOT / "artifacts" / "d16target" / "jpetstore-6-3ebd25fd04f1",
        "evidence": ROOT / "artifacts" / "runs" / "d16-jpetstore-real-repository-transfer-probe" / "20260812T034721Z" / "evidence-summary.json",
        "workload": "jpetstore",
        "aliases": ["jpetstore", "jpetstore-web", "web"],
        "must_not_be_workloads": ["tomcat", "tomee", "wildfly", "liberty", "jetty", "glassfish", "payara", "resin", "maven", "mybatis", "spring", "stripes", "hsqldb", "database"],
        "excluded_paths": [".git/**", "k8s/**", "target/**", "build/**", ".gradle/**"],
    },
}


def json_write(path: Path, value: Any) -> None:
    base.json_write(path, value)


def frozen_evidence(fixture: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    path = FIXTURES[fixture]["evidence"]
    if not path.is_file():
        raise FileNotFoundError(f"required frozen D15/D16 evidence is missing: {path}")
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    facts = document.get("facts")
    if not isinstance(facts, list) or not all(isinstance(item, dict) for item in facts):
        raise RuntimeError(f"frozen evidence has no usable facts: {path}")
    provenance = {
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "generation": document.get("generation"),
        "facts_count": len(facts),
    }
    return facts, provenance


def fixture_truth(fixture: str) -> dict[str, Any]:
    spec = FIXTURES[fixture]
    return {
        "created_before_model_runs": True,
        "repository": spec["repository"],
        "revision": spec["revision"],
        "expected_workloads": {spec["workload"]: {"controller": "Deployment", "aliases": spec["aliases"]}},
        "external_dependencies": {},
        "expected_non_workloads": [],
        "must_not_be_workloads": spec["must_not_be_workloads"],
        "reasoning": "Frozen D15/D16 evaluator truth: one long-running production application service; no required external dependency is in scope.",
    }


def prompt_for(condition: str, fixture: str, facts: list[dict[str, Any]]) -> str:
    target = FIXTURES[fixture]["target"]
    if condition not in CONDITIONS:
        raise ValueError(f"unknown condition: {condition}")
    text = (
        f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
        "Use this frozen deterministic structured repository evidence from the prior probe. Each item is an observable fact with source paths; the extraction makes no Kubernetes workload, controller, or boundary conclusion. Identify the production process from these facts. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\n"
        "Evidence:\n" + d15.render_evidence(facts)
    )
    if condition == "structured-evidence-seed-deployment-criterion":
        text += "\n\nApply only this controller decision criterion:\n> " + SEED_CRITERION
    return text + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def evidence_reliance(response: str, terminal: str, facts: list[dict[str, Any]]) -> dict[str, Any]:
    """Record observable citations/inspections without inferring hidden reasoning."""
    response_lower = response.lower()
    terminal_plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", terminal).lower()
    source_paths = sorted({source for fact in facts for source in fact.get("sources", []) if isinstance(source, str)})
    return {
        "response_cited_source_paths": [path for path in source_paths if path.lower() in response_lower],
        "terminal_observed_source_paths": [path for path in source_paths if path.lower() in terminal_plain],
        "provided_facts": [{"kind": fact.get("kind"), "sources": fact.get("sources", [])} for fact in facts],
        "note": "The exact YAML contract permits no rationale or citations. These fields record only observable source-path mentions in the response/terminal and the frozen facts supplied to Solar; they do not claim access to hidden model reasoning.",
    }


def install_condition(_condition: str, config_dir: Path) -> dict[str, int]:
    (config_dir / "skills").mkdir(parents=True, exist_ok=True)
    return {"lines": 0, "bytes": 0}


def runtime_path(prefix: str) -> Path:
    path = ROOT / "artifacts" / "d17rt" / f"{prefix}-{time.time_ns()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def fixture_checks(fixture: str, target: Path) -> dict[str, bool]:
    try:
        facts, _ = frozen_evidence(fixture)
        source_paths_present = all(
            (target / source).is_file()
            for fact in facts
            for source in fact.get("sources", [])
            if isinstance(source, str)
        )
    except (OSError, ValueError, json.JSONDecodeError):
        source_paths_present = False
    return {
        "fixture_exists": target.is_dir(),
        "fixture_integrity_snapshot_available": bool(base.snapshot(target)) if target.is_dir() else False,
        "frozen_evidence_source_paths_present": source_paths_present,
        "excluded_k8s_absent": not (target / "k8s").exists(),
        "frozen_evidence_readable": FIXTURES[fixture]["evidence"].is_file(),
        "opencode_available": bool(shutil.which("opencode")),
        "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")),
        "no_skill_condition": True,
        "input_ready": False,
        "terminal_response": False,
        "fixture_unchanged": False,
    }


def preflight_one(condition: str, fixture: str, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = FIXTURES[fixture]["target"]
    run_dir = run_root / "preflight" / condition / fixture
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target) if target.is_dir() else {}
    terminal = response = error = ""; pty: Any | None = None; started = time.monotonic()
    checks = fixture_checks(fixture, target); checks["opencode_available"] = bool(shutil.which(args.opencode))
    row: dict[str, Any] = {"probe": "D17-harness-preflight", "condition": condition, "fixture": fixture, "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        if not all(checks[key] for key in ("fixture_exists", "fixture_integrity_snapshot_available", "frozen_evidence_source_paths_present", "excluded_k8s_absent", "frozen_evidence_readable", "opencode_available", "provider_key_available")):
            raise RuntimeError("fixture, frozen evidence, OpenCode, or provider precondition unavailable")
        from winpty import PtyProcess
        runtime = runtime_path(f"pre-{fixture[:4]}-{condition[:5]}")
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
    checks["fixture_unchanged"] = before == (base.snapshot(target) if target.is_dir() else {})
    if not checks["fixture_unchanged"]: row.update({"status": "HARNESS_FAILURE", "reason": "fixture changed during preflight"})
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8"); json_write(run_dir / "run.json", row)
    return row


def run_one(condition: str, fixture: str, repeat: int, run_root: Path, args: argparse.Namespace, facts: list[dict[str, Any]]) -> dict[str, Any]:
    target = FIXTURES[fixture]["target"]; truth = fixture_truth(fixture); run_dir = run_root / condition / fixture / f"repeat-{repeat:02d}"; run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target); terminal = response = error = ""; pty: Any | None = None; started = time.monotonic()
    row: dict[str, Any] = {"probe": "D17-cross-repository-deployment-criterion-probe", "condition": condition, "fixture": fixture, "repeat": repeat, "model": MODEL, "prompt": prompt_for(condition, fixture, facts), "status": "UNAVAILABLE", "completion_rate_eligible": False, "skill_installed": False}
    try:
        if not shutil.which(args.opencode): raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not os.environ.get("UPSTAGE_API_KEY"): raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar execution is unavailable")
        from winpty import PtyProcess
        runtime = runtime_path(f"{fixture[:4]}-{condition[:5]}-{repeat}")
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
    row.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": unchanged, "tool_call_count": calls, "files_read": files, "observed_tools": tools, "model_output": "model-output.txt", "terminal_trace": "terminal.log", "evidence_reliance": evidence_reliance(response, terminal, facts)})
    if not unchanged: row.update({"status": "FAIL", "reason": "fixture changed during evaluation"}); score["qualified_run"] = False
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8"); (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8"); (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8"); json_write(run_dir / "score.json", score); json_write(run_dir / "evidence-reliance.json", row["evidence_reliance"]); json_write(run_dir / "run.json", {key: value for key, value in row.items() if key != "score"})
    return {**row, "score": score}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return d15.summarize(rows)


def decision_for(summary: dict[str, dict[str, dict[str, Any]]]) -> tuple[str, str]:
    b = summary["structured-evidence-seed-deployment-criterion"]
    if any(summary[condition][fixture]["attempts"] != 3 or summary[condition][fixture]["live_attempts"] != 3 for condition in CONDITIONS for fixture in FIXTURES):
        return "INCONCLUSIVE", "A complete three-repeat result is required for both conditions in both repositories."
    controllers = {fixture: b[fixture]["controller_correct"] for fixture in FIXTURES}
    if all(value == 3 for value in controllers.values()):
        return "DEPLOYMENT_CRITERION_GENERALIZES", "The same criterion produced correct Deployment decisions in all three repetitions for both repositories."
    if sum(value == 3 for value in controllers.values()) == 1:
        return "LIFECYCLE_EVIDENCE_REPOSITORY_GAP", "The criterion reliably fixed only one repository."
    if all(value == 0 for value in controllers.values()):
        return "CRITERION_INSUFFICIENT", "The criterion did not produce a correct controller decision in either repository."
    return "CONTROLLER_REASONING_UNSTABLE", "Controller decisions varied without the required stable three-repeat pattern."


def markdown(report: dict[str, Any]) -> str:
    lines = ["# D17 — Cross-Repository Deployment Criterion Probe", "", "## Result", "", f"`{report['decision']}` — {report['decision_rationale']}", "", "| Condition | Repository | Workload | Controller | Dependency | Semantic | Exact contract |", "|---|---|---:|---:|---:|---:|---:|"]
    labels = {"structured-evidence-only": "A — Structured Evidence only", "structured-evidence-seed-deployment-criterion": "B — Structured Evidence + Seed Deployment Criterion"}
    for condition in CONDITIONS:
        for fixture in FIXTURES:
            item = report["summary"][condition][fixture]
            lines.append(f"| {labels[condition]} | {fixture} | {item['workload_set_correct']}/3 | {item['controller_correct']}/3 | {item['external_dependency_classification_correct']}/3 | {item['semantic_yaml_parseable']}/3 | {item['exact_output_contract_adherence']}/3 |")
    lines += ["", "## Treatment control", "", "Both conditions received byte-identified frozen evidence from D15/D16. B added only the stated runtime-semantics criterion—no repository-specific evidence, filename, framework mapping, or other controller rule. Per-run `evidence-reliance.json` records observable citations and source-path mentions; the exact YAML contract does not allow the model to provide a rationale or expose internal reasoning.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="D17 cross-repository Deployment criterion probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d17-cross-repository-deployment-criterion-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(); run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    frozen = {fixture: frozen_evidence(fixture) for fixture in FIXTURES}
    json_write(run_root / "ground-truth.json", {fixture: fixture_truth(fixture) for fixture in FIXTURES})
    json_write(run_root / "frozen-evidence-provenance.json", {fixture: provenance for fixture, (_, provenance) in frozen.items()})
    preflight = [preflight_one(condition, fixture, run_root, args) for condition in CONDITIONS for fixture in FIXTURES]
    passed = all(row["status"] == "PASS" for row in preflight)
    json_write(run_root / "preflight-summary.json", {"probe": "D17-harness-preflight", "model": MODEL, "gate": "All four repository/condition preflights must pass before any scored trajectory may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False)); return 0 if passed else 2
    runs = [run_one(condition, fixture, repeat, run_root, args, frozen[fixture][0]) for condition in CONDITIONS for fixture in FIXTURES for repeat in range(1, 4)]
    summary = {condition: {fixture: summarize([row for row in runs if row["condition"] == condition and row["fixture"] == fixture]) for fixture in FIXTURES} for condition in CONDITIONS}
    decision, rationale = decision_for(summary)
    report = {"probe": "D17-cross-repository-deployment-criterion-probe", "model": MODEL, "repositories": {fixture: {"repository": spec["repository"], "revision": spec["revision"], "frozen_evidence": frozen[fixture][1]} for fixture, spec in FIXTURES.items()}, "conditions": {"structured-evidence-only": "Frozen D15/D16 structured evidence only", "structured-evidence-seed-deployment-criterion": "Same frozen structured evidence plus exactly the stated seed criterion"}, "seed_deployment_criterion": SEED_CRITERION, "contract": d04.DIAGNOSTIC_CONTRACT, "ground_truth": "ground-truth.json", "preflight": preflight, "runs": runs, "summary": summary, "decision": decision, "decision_rationale": rationale, "isolation": {"production_skill_modified": False, "structured_evidence_extractor_modified": False, "excluded_paths": {fixture: spec["excluded_paths"] for fixture, spec in FIXTURES.items()}, "forbidden_accesses": sum(item["score"]["forbidden_k8s_access_count"] for item in runs)}}
    json_write(run_root / "run-summary.json", report); (run_root / "D17-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": summary}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
