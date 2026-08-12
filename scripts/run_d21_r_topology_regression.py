#!/usr/bin/env python3
"""D21-R: final fixed-repeat topology regression over frozen D21-F evidence.

This is a single-condition regression, not an ablation.  It freezes the D21-F
facts before one host smoke, then executes exactly two scored repetitions for
each of the four existing sanitized snapshots.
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
import run_d19_topology_generalization_probe as d19
import rescore_d20_semantics as d20s


ROOT = Path(__file__).resolve().parents[1]
MODEL = "upstage/solar-pro2"
REPOS = tuple(d19.REPOS)
SNAPSHOT_ROOT = d19.SNAPSHOT_ROOT
D21F_RUN = ROOT / "artifacts" / "runs" / "d21-f-generic-identity-runtime-ownership-evidence" / "20260812T074413Z"
D19_BASELINE = d19.D19_BASELINE
PRIOR_PREFLIGHT = ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T054825Z" / "preflight-summary.json"
DEPLOYMENT_CRITERION = "If a production workload is intended to remain running as an application service, and there is no evidence that it requires finite or scheduled execution, one instance per node, stable replica identity, or ordered stateful lifecycle, classify it as a Kubernetes Deployment."
WORKLOAD_BOUNDARY_CRITERION = "Classify a component as a repository-owned application workload only when repository evidence anchors it to its own executable production process or production start definition. A directory, module, package, build artifact, Compose service, port, or dependency is not sufficient by itself. A service represented only by a third-party image, with no repository-owned implementation or build/runtime definition, should be treated as an external dependency rather than a repository-owned application workload."
PREFLIGHT_PROMPT = "This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. Return one short acknowledgement and then stop."
FORBIDDEN = re.compile(r"(?i)(is_workload|not_workload|independent_lifecycle|deployable|controller|microservice|monolith|workload_count|expected topology)")


def write(path: Path, value: Any) -> None:
    base.json_write(path, value)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_sha(target: Path) -> str:
    return hashlib.sha256(json.dumps(base.snapshot(target), sort_keys=True).encode()).hexdigest()


def provider_config(args: argparse.Namespace) -> dict[str, Any]:
    """Build the isolated OpenAI-compatible provider configuration."""
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": f"{args.provider}/{args.model}",
        "provider": {
            args.provider: {
                "npm": "@ai-sdk/openai-compatible",
                "name": args.provider,
                "options": {"baseURL": args.base_url, "apiKey": f"{{env:{args.api_key_env}}}"},
                "models": {args.model: {"name": args.model}},
            }
        },
        "permission": {"edit": "deny", "bash": {"*": "deny"}, "webfetch": "deny", "websearch": "deny", "task": "deny", "external_directory": {"*": "allow"}},
    }


def provider_key(args: argparse.Namespace) -> str | None:
    return args.api_key or os.environ.get(args.api_key_env)


def launch(target: Path, runtime: Path, args: argparse.Namespace) -> tuple[Any, d04.TerminalPump, str, Path]:
    """Launch OpenCode with an isolated, per-run provider configuration."""
    from winpty import PtyProcess

    config_dir, config_path = runtime / "config", runtime / "opencode.json"
    config = provider_config(args)
    config["permission"]["external_directory"] = {f"{(config_dir / 'skills').resolve().as_posix()}/**": "allow"}
    write(config_path, config)
    home = runtime / "home"
    for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
        directory.mkdir(parents=True, exist_ok=True)
    allowed = ("PATH", "PATHEXT", "SYSTEMROOT", "ComSpec", "LANG", "LC_ALL", "TERM", "COLORTERM", "NO_COLOR")
    env = {key: os.environ[key] for key in allowed if os.environ.get(key)}
    env[args.api_key_env] = provider_key(args) or ""
    env.setdefault("TERM", "xterm-256color")
    env.setdefault("COLORTERM", "truecolor")
    env.update({"HOME": str(home), "USERPROFILE": str(home), "OPENCODE_CONFIG": str(config_path), "OPENCODE_CONFIG_DIR": str(config_dir), "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local" / "share"), "XDG_STATE_HOME": str(home / ".local" / "state"), "XDG_CACHE_HOME": str(home / ".cache"), "APPDATA": str(home / "AppData" / "Roaming"), "LOCALAPPDATA": str(home / "AppData" / "Local"), "TEMP": str(home / "tmp"), "TMP": str(home / "tmp"), "PYWINPTY_BLOCK": "0", "OPENCODE_DISABLE_AUTOUPDATE": "1"})
    pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
    pump, terminal, deadline = d04.TerminalPump(pty), "", time.monotonic() + min(90, args.timeout)
    while time.monotonic() < deadline:
        terminal = pump.append_to(terminal)
        if "Ask anything" in terminal:
            return pty, pump, terminal, home
        time.sleep(0.1)
    try:
        pty.terminate(force=True)
    except OSError:
        pass
    raise RuntimeError("OpenCode PTY did not reach input-ready state")


def runtime_path(label: str) -> Path:
    path = ROOT / "artifacts" / "d21rt" / f"{label}-{time.time_ns()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def prompt(target: Path, facts: list[dict[str, Any]]) -> str:
    return (
        f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
        "Use this frozen D21-F deterministic structured repository evidence. Each item is an observable fact with source paths; extraction makes no workload, controller, or boundary conclusion. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\n"
        "Evidence:\n" + d15.render_evidence(facts)
        + "\n\nApply exactly these two reasoning criteria and no other reasoning rule:\n> "
        + WORKLOAD_BOUNDARY_CRITERION
        + "\n\n> " + DEPLOYMENT_CRITERION
        + "\n\n" + d04.DIAGNOSTIC_CONTRACT
    )


def deterministic_checks(facts: dict[str, list[dict[str, Any]]], validation: dict[str, Any], audit: dict[str, Any], truth_path: Path) -> dict[str, Any]:
    checks: dict[str, Any] = {
        "d21_f_validation_ready": validation.get("classification") == "IDENTITY_AND_OWNERSHIP_EVIDENCE_READY",
        "d21_f_evidence_hash_matches_validation": d20s.hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == validation.get("new_evidence_sha256"),
        "ground_truth_hash": sha(truth_path),
        "ground_truth_matches_d19_baseline": sha(truth_path) == sha(D19_BASELINE / "ground-truth.json"),
        "deployment_criterion_unchanged": DEPLOYMENT_CRITERION == d19.CRITERION,
        "workload_boundary_criterion_unchanged": WORKLOAD_BOUNDARY_CRITERION == "Classify a component as a repository-owned application workload only when repository evidence anchors it to its own executable production process or production start definition. A directory, module, package, build artifact, Compose service, port, or dependency is not sufficient by itself. A service represented only by a third-party image, with no repository-owned implementation or build/runtime definition, should be treated as an external dependency rather than a repository-owned application workload.",
    }
    per_repo: dict[str, Any] = {}
    for name in REPOS:
        target = SNAPSHOT_ROOT / name
        per_repo[name] = {
            "source_paths_present": all((target / source).is_file() for fact in facts.get(name, []) for source in fact.get("sources", []) if isinstance(source, str)),
            "extractor_has_no_workload_or_controller_conclusions": not any(FORBIDDEN.search(json.dumps(fact)) for fact in facts.get(name, [])),
            "snapshot_sha256": snapshot_sha(target) if target.is_dir() else None,
            "snapshot_hash_matches_d21_f": snapshot_sha(target) == validation.get("snapshot_sha256", {}).get(name) if target.is_dir() else False,
            "snapshot_hash_matches_d19_audit": snapshot_sha(target) == audit.get(name, {}).get("sanitized_snapshot_sha256") if target.is_dir() else False,
            "snapshot_leakage_absent": not d19.content_leaks(target) if target.is_dir() else False,
            "evidence_readable": isinstance(facts.get(name), list) and bool(facts.get(name)),
        }
    checks["repositories"] = per_repo
    boolean_checks = ("d21_f_validation_ready", "d21_f_evidence_hash_matches_validation", "ground_truth_matches_d19_baseline", "deployment_criterion_unchanged", "workload_boundary_criterion_unchanged")
    checks["all_passed"] = all(checks[key] is True for key in boolean_checks) and all(all(value is True for key, value in row.items() if key != "snapshot_sha256") for row in per_repo.values())
    return checks


def host_smoke(target: Path, facts: list[dict[str, Any]], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    directory = run_root / "smoke" / "repo-01"
    directory.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error, started, pty = base.snapshot(target), "", "", "", time.monotonic(), None
    checks = {"fixture_exists": target.is_dir(), "evidence_readable": bool(facts), "opencode_available": bool(shutil.which(args.opencode)), "provider_key_available": bool(provider_key(args)), "input_ready": False, "terminal_response": False, "snapshot_unchanged": False}
    row: dict[str, Any] = {"probe": "D21-R-host-readiness-smoke", "fixture": "repo-01", "model": MODEL, "prompt": PREFLIGHT_PROMPT, "checks": checks, "status": "HARNESS_FAILURE"}
    try:
        if not all(checks[key] for key in ("fixture_exists", "evidence_readable", "opencode_available", "provider_key_available")):
            raise RuntimeError("fixture, evidence, OpenCode, or provider prerequisite failed")
        pty, pump, terminal, home = launch(target, runtime_path("pre-01"), args)
        checks["input_ready"] = True
        known = {item["id"] for item in d04.completed_assistants(home)}
        pty.write(PREFLIGHT_PROMPT + "\r")
        terminal, observed, timed = d04.wait_for_response(pump, home, known, terminal, min(60, args.timeout))
        response = observed or ""
        checks["terminal_response"] = observed is not None and not timed
        if not checks["terminal_response"]:
            raise RuntimeError("OpenCode did not persist a terminal preflight response")
        row.update(status="PASS", reason=None)
    except Exception as exc:
        error = str(exc)
        row["reason"] = error
    finally:
        if pty is not None and pty.isalive():
            try:
                pty.terminate(force=True)
            except OSError:
                pass
    checks["snapshot_unchanged"] = before == base.snapshot(target)
    if not checks["snapshot_unchanged"]:
        row.update(status="HARNESS_FAILURE", reason="sanitized snapshot changed during host smoke")
    row.update(elapsed_ms=round((time.monotonic() - started) * 1000), model_output="model-output.txt", terminal_trace="terminal.log")
    (directory / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (directory / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (directory / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    write(directory / "run.json", row)
    return row


def raw_contract_score(response: str, completed: bool, truth: dict[str, Any]) -> dict[str, Any]:
    score = d15.score_output(response, completed, truth)
    score["serialization_failure"] = bool(completed and not score.get("exact_output_contract_adherence"))
    return score


def semantic_score(response: str, completed: bool, truth: dict[str, Any], run_root: Path, name: str, repeat: int) -> tuple[dict[str, Any], dict[str, Any]]:
    outcome = d20s.normalize(response)
    record = {key: outcome[key] for key in ("normalization_rule", "normalization_applied", "trailing_prose_removed", "fence_removed", "raw_parse_error")}
    payload = outcome["payload"]
    if payload is None:
        score = raw_contract_score("", False, truth)
        d19.augment(score, "", truth)
        record.update(semantic_recoverability="SEMANTIC_UNRECOVERABLE", normalized_payload=None, recovered_payload_sha256=None)
        return score, record
    score = d20s.semantic_score(payload, completed, truth)
    if outcome["normalization_applied"]:
        payload_path = run_root / "normalized-payloads" / name / f"repeat-{repeat:02d}.yaml"
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        payload_path.write_text(payload, encoding="utf-8")
        record["normalized_payload"] = str(payload_path.relative_to(ROOT)).replace("\\", "/")
    else:
        record["normalized_payload"] = None
    record.update(semantic_recoverability="RECOVERED", recovered_payload_sha256=hashlib.sha256(payload.encode()).hexdigest())
    return score, record


def run_one(name: str, repeat: int, target: Path, facts: list[dict[str, Any]], truth: dict[str, Any], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    directory = run_root / name / f"repeat-{repeat:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error, started, pty = base.snapshot(target), "", "", "", time.monotonic(), None
    row: dict[str, Any] = {"probe": "D21-R-final-real-repository-topology-regression", "fixture": name, "repeat": repeat, "model": MODEL, "prompt": prompt(target, facts), "status": "UNAVAILABLE", "completion_rate_eligible": False}
    try:
        if not shutil.which(args.opencode):
            raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not provider_key(args):
            raise RuntimeError(f"{args.api_key_env} is not set")
        pty, pump, terminal, home = launch(target, runtime_path(f"{name[-2:]}-r{repeat}"), args)
        known = {item["id"] for item in d04.completed_assistants(home)}
        pty.write(row["prompt"] + "\r")
        terminal, observed, timed = d04.wait_for_response(pump, home, known, terminal, args.timeout)
        response = observed or ""
        row.update(completion_rate_eligible=True, timed_out=timed, status="PASS" if observed is not None else "FAIL", reason=None if observed is not None else f"response timeout after {args.timeout}s")
    except Exception as exc:
        error = str(exc)
        row.update(status="HARNESS_FAILURE", reason=error, timed_out=False, completion_rate_eligible=False)
    finally:
        if pty is not None and pty.isalive():
            try:
                pty.terminate(force=True)
            except OSError:
                pass
    raw = raw_contract_score(response, row["status"] == "PASS", truth)
    semantic, normalization = semantic_score(response, row["status"] == "PASS", truth, run_root, name, repeat)
    failures, forbidden = d15.failed_reads(terminal), d15.forbidden_access(terminal)
    calls, files, tools = d15.terminal_metrics(terminal)
    semantic.update(failed_speculative_reads=len(failures) + len(forbidden), failed_speculative_read_lines=failures, forbidden_k8s_accesses=forbidden, forbidden_k8s_access_count=len(forbidden), timeout=bool(row.get("timed_out", False)))
    unchanged = before == base.snapshot(target)
    row.update(elapsed_ms=round((time.monotonic() - started) * 1000), snapshot_unchanged=unchanged, tool_call_count=calls, files_read=files, observed_tools=tools, model_output="model-output.txt", terminal_trace="terminal.log", raw_contract_score=raw, semantic_score=semantic, semantic_normalization=normalization)
    if not unchanged:
        row.update(status="HARNESS_FAILURE", reason="sanitized snapshot changed during scored run")
    (directory / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (directory / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (directory / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    write(directory / "score.json", {"raw_contract": raw, "semantic": semantic, "normalization": normalization})
    write(directory / "run.json", row)
    return row


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [row["semantic_score"] for row in rows]
    raw = [row["raw_contract_score"] for row in rows]
    return {"attempts": len(rows), "semantic_exact_workload": sum(bool(score.get("workload_set_correct")) for score in scores), "controller_correct": sum(bool(score.get("controller_correct")) for score in scores), "workload_precision": sum(float(score.get("workload_precision", 0)) for score in scores) / len(scores), "workload_recall": sum(float(score.get("workload_recall", 0)) for score in scores) / len(scores), "fabricated_workloads": sum(int(score.get("fabricated_workloads") or 0) for score in scores), "missed_workloads": sum(int(score.get("missed_workloads") or 0) for score in scores), "module_aggregator_false_positives": sum(int(score.get("module_as_workload_false_positives") or 0) + int(score.get("shared_library_false_positives") or 0) for score in scores), "third_party_infrastructure_false_positives": sum(int(score.get("third_party_infrastructure_as_workload_false_positives") or 0) for score in scores), "external_dependency_correct": sum(bool(score.get("external_dependency_classification_correct")) for score in scores), "raw_yaml_parseable": sum(bool(score.get("raw_yaml_parseable")) for score in raw), "exact_contract_adherence": sum(bool(score.get("exact_output_contract_adherence")) for score in raw), "serialization_failures": sum(bool(score.get("serialization_failure")) for score in raw), "semantic_normalizations": sum(bool(row["semantic_normalization"]["normalization_applied"]) for row in rows)}


def signatures(rows: list[dict[str, Any]]) -> set[tuple[Any, ...]]:
    return {(row["semantic_score"].get("workload_set_correct"), row["semantic_score"].get("controller_correct"), row["semantic_score"].get("external_dependency_classification_correct"), tuple(row["semantic_score"].get("workload_ids", [])), tuple(sorted(row["semantic_score"].get("controllers", {}).items()))) for row in rows}


def classify(rows: list[dict[str, Any]]) -> tuple[str, str]:
    if any(row["status"] == "HARNESS_FAILURE" or not row.get("completion_rate_eligible") for row in rows):
        return "HARNESS_FAILURE", "A scored trajectory encountered a harness failure or did not produce a terminal response."
    by_repo = {name: [row for row in rows if row["fixture"] == name] for name in REPOS}
    if any(len(signatures(by_repo[name])) != 1 for name in REPOS):
        return "MODEL_INSTABILITY", "At least one repository split semantically across its fixed two repetitions; no additional repetition was run."
    scores = [row["semantic_score"] for row in rows]
    exact = all(score.get("workload_set_correct") for score in scores)
    controllers = all(score.get("controller_correct") for score in scores)
    fabricated = sum(int(score.get("fabricated_workloads") or 0) for score in scores)
    missed = sum(int(score.get("missed_workloads") or 0) for score in scores)
    if exact and controllers and not fabricated and not missed:
        if any(not row["raw_contract_score"].get("exact_output_contract_adherence") for row in rows):
            return "TOPOLOGY_BASELINE_READY_WITH_SERIALIZATION_GAP", "All eight semantic workload and controller results are correct; raw output contract failures are reported separately."
        return "TOPOLOGY_BASELINE_READY", "All eight semantic workload and controller results are correct with no fabricated or missed workloads."
    repo01 = by_repo["repo-01"]
    repo04 = by_repo["repo-04"]
    if any(score.get("module_as_workload_false_positives") or score.get("shared_library_false_positives") for row in repo01 for score in [row["semantic_score"]]):
        return "IDENTITY_FAILURE_REMAINS", "Repo-01 still promoted an aggregator, module, or library identity instead of the executable child artifact."
    if any(score.get("third_party_infrastructure_as_workload_false_positives") for row in repo04 for score in [row["semantic_score"]]):
        return "OWNERSHIP_FAILURE_REMAINS", "Repo-04 still promoted an image-only dependency to a repository-owned workload."
    if any(not row["semantic_score"].get("workload_set_correct") for row in by_repo["repo-02"] + by_repo["repo-03"]):
        return "REGRESSION", "A repo-02 or repo-03 regression control failed semantic workload topology."
    return "INCONCLUSIVE", "The fixed results did not satisfy the topology-ready gates or a single specified residual failure classification."


def markdown(report: dict[str, Any]) -> str:
    lines = ["# D21-R — Final Real-Repository Topology Regression", "", "## Classification", "", f"`{report['classification']}` — {report['classification_rationale']}", "", "## Per-repository results", "", "| Repo | Semantic workload | Controller | Fabricated | Missed | Exact contract | Stability |", "|---|---|---|---:|---:|---|---|"]
    for name in REPOS:
        item = report["summary"][name]
        repo_rows = [row for row in report["runs"] if row["fixture"] == name]
        stability = "stable" if len(signatures(repo_rows)) == 1 else "unstable (fixed 1/2 semantic split; no rerun)"
        lines.append(f"| {name} | {item['semantic_exact_workload']}/2 | {item['controller_correct']}/2 | {item['fabricated_workloads']} | {item['missed_workloads']} | {item['exact_contract_adherence']}/2 | {stability} |")
    total = report["aggregate"]
    lines += ["", "## Aggregate semantic scoring", "", f"- Exact workload boundary: {total['semantic_exact_workload']}/8; controller correctness: {total['controller_correct']}/8; fabricated workloads: {total['fabricated_workloads']}; missed workloads: {total['missed_workloads']}.", f"- Raw YAML parseable: {total['raw_yaml_parseable']}/8; exact contract adherence: {total['exact_contract_adherence']}/8; serialization failures: {total['serialization_failures']}/8.", "", "## D20-S comparison", "", "| Repo | D20-S (seed criterion) | D21-R |", "|---|---|---|"]
    before = {"repo-01": "0/2 exact; aggregator identity selected", "repo-02": "2/2 semantic exact (both serialization failures)", "repo-03": "2/2 semantic exact", "repo-04": "0/2 exact; Flower promoted"}
    for name in REPOS:
        item = report["summary"][name]
        lines.append(f"| {name} | {before[name]} | {item['semantic_exact_workload']}/2 exact; controller {item['controller_correct']}/2; contract {item['exact_contract_adherence']}/2 |")
    lines += ["", "## Evidence, isolation, and stop condition", "", "- D21-F evidence was copied and hashed before the smoke and first scored run. Deterministic checks covered source paths, no workload/controller conclusions, snapshot hashes, unchanged ground truth, and both exact criteria.", "- One host-context OpenCode readiness smoke passed before the eight scored trajectories. Raw outputs and terminal traces are retained per run. D20-S Rules 1–4 were used for semantic scoring only; raw outputs were not modified.", "- Exactly eight scored runs were started (four repositories × two repetitions). No tuning, repository repair, or additional topology experiment was started.", ""]
    return "\n".join(lines)


def render_existing(run_root: Path) -> int:
    """Re-score saved raw outputs only; never starts OpenCode or another run."""
    report_path = run_root / "run-summary.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    provenance_path = run_root / "frozen-evidence-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["copied_frozen_evidence_sha256"] = sha(run_root / "frozen-evidence.json")
    write(provenance_path, provenance)
    truths = json.loads((run_root / "ground-truth.json").read_text(encoding="utf-8"))
    rows = report.get("runs", [])
    for row in rows:
        name, repeat = row["fixture"], int(row["repeat"])
        response = (run_root / name / f"repeat-{repeat:02d}" / "model-output.txt").read_text(encoding="utf-8")
        completed = bool(row.get("completion_rate_eligible") and row.get("status") == "PASS")
        raw = raw_contract_score(response, completed, truths[name])
        semantic, normalization = semantic_score(response, completed, truths[name], run_root, name, repeat)
        row.update(raw_contract_score=raw, semantic_score=semantic, semantic_normalization=normalization)
        directory = run_root / name / f"repeat-{repeat:02d}"
        write(directory / "score.json", {"raw_contract": raw, "semantic": semantic, "normalization": normalization})
        write(directory / "run.json", row)
    report["summary"] = {name: summary([row for row in rows if row["fixture"] == name]) for name in REPOS}
    report["aggregate"] = summary(rows)
    report["classification"], report["classification_rationale"] = classify(rows)
    write(report_path, report)
    content = markdown(report)
    (run_root / "D21-R-REPORT.md").write_text(content, encoding="utf-8")
    (ROOT / "D21-R-REPORT.md").write_text(content, encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": report["classification"], "scored_runs": len(rows), "mode": "offline-rescore"}, ensure_ascii=False))
    return 0


def main() -> int:
    global MODEL
    parser = argparse.ArgumentParser(description="D21-R final topology regression")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d21-r-final-real-repository-topology-regression")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--provider", default="upstage")
    parser.add_argument("--model", default="solar-pro2")
    parser.add_argument("--base-url", default="https://api.upstage.ai/v1")
    parser.add_argument("--api-key-env", default="UPSTAGE_API_KEY")
    parser.add_argument("--api-key", help="per-run provider key; used only in the isolated runtime environment")
    parser.add_argument("--root-report", type=Path, default=ROOT / "D21-R-REPORT.md")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--render-existing", type=Path, help="offline-only re-score of an existing D21-R run root")
    args = parser.parse_args()
    MODEL = f"{args.provider}/{args.model}"
    if args.render_existing:
        return render_existing(args.render_existing.resolve())
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    evidence_path, validation_path = D21F_RUN / "regenerated-evidence.json", D21F_RUN / "validation-summary.json"
    truth_path, audit_path = D19_BASELINE / "ground-truth.json", D19_BASELINE / "sanitization-audit.json"
    required = (evidence_path, validation_path, truth_path, audit_path, PRIOR_PREFLIGHT)
    if not all(path.is_file() for path in required):
        raise FileNotFoundError("D21-R requires frozen D21-F evidence, validation, D19 truth/audit, and the validated host preflight")
    facts = json.loads(evidence_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    truths = json.loads(truth_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    verification = deterministic_checks(facts, validation, audit, truth_path)
    provenance = {"source_d21_f_run": str(D21F_RUN.relative_to(ROOT)).replace("\\", "/"), "frozen_evidence_file": "regenerated-evidence.json", "frozen_evidence_sha256": sha(evidence_path), "validation_summary_sha256": sha(validation_path), "validation_classification": validation.get("classification"), "frozen_before_first_run": True}
    write(run_root / "frozen-evidence.json", facts)
    provenance["copied_frozen_evidence_sha256"] = sha(run_root / "frozen-evidence.json")
    write(run_root / "frozen-evidence-provenance.json", provenance)
    write(run_root / "ground-truth.json", truths)
    write(run_root / "deterministic-verification.json", verification)
    write(run_root / "provider-config.json", {"provider": args.provider, "model": args.model, "base_url": args.base_url, "api_key_env": args.api_key_env})
    write(run_root / "prior-host-preflight.json", json.loads(PRIOR_PREFLIGHT.read_text(encoding="utf-8")))
    if not verification["all_passed"]:
        report = {"probe": "D21-R-final-real-repository-topology-regression", "model": MODEL, "classification": "HARNESS_FAILURE", "classification_rationale": "Pre-run deterministic evidence, snapshot, ground-truth, criterion, or leakage verification failed.", "deterministic_verification": verification, "runs": [], "summary": {}, "isolation": {"production_skill_modified": False, "structured_evidence_extractor_modified": False, "seed_workload_boundary_criterion_modified": False, "validated_deployment_criterion_modified": False, "snapshots_modified": False, "ground_truth_modified": False, "scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D21-R-REPORT.md").write_text("# D21-R — Final Real-Repository Topology Regression\n\n`HARNESS_FAILURE`\n", encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "classification": "HARNESS_FAILURE"}, ensure_ascii=False)); return 2
    if args.verify_only:
        print(json.dumps({"run_root": str(run_root), "verification_passed": True}, ensure_ascii=False)); return 0
    smoke = host_smoke(SNAPSHOT_ROOT / "repo-01", facts["repo-01"], run_root, args)
    write(run_root / "preflight-summary.json", {"probe": "D21-R-pre-score-gate", "model": MODEL, "validated_prior_eight_condition_preflight": str(PRIOR_PREFLIGHT.relative_to(ROOT)).replace("\\", "/"), "deterministic_verification": verification, "host_context_smoke": smoke, "passed": smoke["status"] == "PASS"})
    if smoke["status"] != "PASS":
        report = {"probe": "D21-R-final-real-repository-topology-regression", "model": MODEL, "classification": "HARNESS_FAILURE", "classification_rationale": "The required host-context readiness smoke failed; no scored run was started.", "deterministic_verification": verification, "smoke": smoke, "runs": [], "summary": {}, "isolation": {"production_skill_modified": False, "structured_evidence_extractor_modified": False, "seed_workload_boundary_criterion_modified": False, "validated_deployment_criterion_modified": False, "snapshots_modified": False, "ground_truth_modified": False, "scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D21-R-REPORT.md").write_text("# D21-R — Final Real-Repository Topology Regression\n\n`HARNESS_FAILURE`\n", encoding="utf-8")
        print(json.dumps({"run_root": str(run_root), "classification": "HARNESS_FAILURE"}, ensure_ascii=False)); return 2
    rows = [run_one(name, repeat, SNAPSHOT_ROOT / name, facts[name], truths[name], run_root, args) for name in REPOS for repeat in range(1, 3)]
    per_repo = {name: summary([row for row in rows if row["fixture"] == name]) for name in REPOS}
    aggregate = summary(rows)
    classification, rationale = classify(rows)
    report = {"probe": "D21-R-final-real-repository-topology-regression", "model": MODEL, "condition": "Frozen D21-F structured evidence plus exactly the Seed Workload Boundary Criterion and validated Deployment criterion", "seed_workload_boundary_criterion": WORKLOAD_BOUNDARY_CRITERION, "validated_deployment_criterion": DEPLOYMENT_CRITERION, "contract": d04.DIAGNOSTIC_CONTRACT, "frozen_evidence": "frozen-evidence.json", "frozen_evidence_provenance": "frozen-evidence-provenance.json", "deterministic_verification": verification, "smoke": smoke, "runs": rows, "summary": per_repo, "aggregate": aggregate, "classification": classification, "classification_rationale": rationale, "isolation": {"production_skill_modified": False, "structured_evidence_extractor_modified": False, "seed_workload_boundary_criterion_modified": False, "validated_deployment_criterion_modified": False, "snapshots_modified": False, "ground_truth_modified": False, "scored_runs": len(rows)}}
    write(run_root / "run-summary.json", report)
    (run_root / "D21-R-REPORT.md").write_text(markdown(report), encoding="utf-8")
    args.root_report.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification, "scored_runs": len(rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
