#!/usr/bin/env python3
"""D20: frozen D19-F workload-boundary criterion probe.

This deliberately reuses D19-F evidence and D19 snapshots.  The evaluator
keeps truth and provenance outside the Solar-visible repository roots.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d15_spring_petclinic_probe as d15
import run_d19_topology_generalization_probe as d19


ROOT = Path(__file__).resolve().parents[1]
MODEL = "upstage/solar-pro2"
CONDITIONS = ("frozen-evidence-deployment-criterion", "frozen-evidence-deployment-and-workload-boundary-criterion")
DEPLOYMENT_CRITERION = d19.CRITERION
WORKLOAD_BOUNDARY_CRITERION = ("Classify a component as a repository-owned application workload only when repository evidence anchors it to its own executable production process or production start definition. A directory, module, package, build artifact, Compose service, port, or dependency is not sufficient by itself. A service represented only by a third-party image, with no repository-owned implementation or build/runtime definition, should be treated as an external dependency rather than a repository-owned application workload.")
D19F_RUN = d19.D19F_RUN
D19_BASELINE = d19.D19_BASELINE
PRIOR_PREFLIGHT = ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T054825Z" / "preflight-summary.json"
PREFLIGHT_PROMPT = d19.PREFLIGHT_PROMPT


def write(path: Path, value: Any) -> None:
    base.json_write(path, value)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def runtime_path(label: str) -> Path:
    value = ROOT / "artifacts" / "d20rt" / f"{label}-{time.time_ns()}"
    value.mkdir(parents=True, exist_ok=True)
    return value


def prompt(condition: str, target: Path, facts: list[dict[str, Any]]) -> str:
    text = (f"Repository root for this run: {target}. Analyze only this supplied root. Do not access its parent or any path outside it.\n\n"
            "Use this frozen D19-F deterministic structured repository evidence. Each item is an observable fact with source paths; extraction makes no workload, controller, or boundary conclusion. Inspect only cited source paths if necessary; do not scan or guess other paths.\n\nEvidence:\n"
            + d15.render_evidence(facts)
            + "\n\nApply only this controller decision criterion:\n> " + DEPLOYMENT_CRITERION)
    if condition == CONDITIONS[1]:
        text += "\n\nApply only this workload-boundary criterion:\n> " + WORKLOAD_BOUNDARY_CRITERION
    return text + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def preflight(condition: str, name: str, target: Path, facts: list[dict[str, Any]], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    # d19's condition-specific preflight checks fixture integrity, a new isolated
    # runtime, input readiness, terminal response, and snapshot stability.
    return d19.preflight_one(condition, name, target, facts, run_root, args)


def run_one(condition: str, name: str, repeat: int, target: Path, facts: list[dict[str, Any]], truth: dict[str, Any], run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    directory = run_root / condition / name / f"repeat-{repeat:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    before, terminal, response, error, started, pty = base.snapshot(target), "", "", "", time.monotonic(), None
    row: dict[str, Any] = {"probe": "D20-seed-workload-boundary-criterion", "condition": condition, "fixture": name, "repeat": repeat, "model": MODEL, "prompt": prompt(condition, target, facts), "status": "UNAVAILABLE", "completion_rate_eligible": False}
    try:
        if not shutil.which(args.opencode):
            raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not d19.os.environ.get("UPSTAGE_API_KEY"):
            raise RuntimeError("UPSTAGE_API_KEY is not set")
        pty, pump, terminal, home = d19.launch(target, runtime_path(f"{name[-2:]}-{condition[:4]}-{repeat}"), args)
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
    score = d15.score_output(response, row["status"] == "PASS", truth)
    d19.augment(score, response, truth)
    failures, forbidden = d15.failed_reads(terminal), d15.forbidden_access(terminal)
    calls, files, tools = d15.terminal_metrics(terminal)
    score.update(failed_speculative_reads=len(failures) + len(forbidden), failed_speculative_read_lines=failures, forbidden_k8s_accesses=forbidden, forbidden_k8s_access_count=len(forbidden), timeout=bool(row.get("timed_out", False)))
    unchanged = before == base.snapshot(target)
    row.update(elapsed_ms=round((time.monotonic() - started) * 1000), snapshot_unchanged=unchanged, tool_call_count=calls, files_read=files, observed_tools=tools, model_output="model-output.txt", terminal_trace="terminal.log")
    if not unchanged:
        row.update(status="HARNESS_FAILURE", reason="sanitized snapshot changed during scored run")
    (directory / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (directory / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (directory / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    write(directory / "score.json", score)
    write(directory / "run.json", row)
    return {**row, "score": score}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [row["score"] for row in rows]
    bools = ("workload_set_correct", "controller_correct", "semantic_yaml_correctness", "exact_output_contract_adherence", "external_dependency_classification_correct")
    totals = ("fabricated_workloads", "missed_workloads", "third_party_infrastructure_as_workload_false_positives", "module_as_workload_false_positives", "shared_library_false_positives")
    return {"attempts": len(rows), "workload_precision": sum(s["workload_precision"] for s in scores) / len(scores), "workload_recall": sum(s["workload_recall"] for s in scores) / len(scores), **{key: sum(bool(s.get(key)) for s in scores) for key in bools}, **{key: sum(int(s.get(key, 0)) for s in scores) for key in totals}}


def signatures(rows: list[dict[str, Any]]) -> set[tuple[Any, ...]]:
    return {(r["score"].get("workload_set_correct"), r["score"].get("controller_correct"), r["score"].get("external_dependency_classification_correct"), tuple(r["score"].get("workload_ids", [])), tuple(sorted(r["score"].get("controllers", {}).items()))) for r in rows}


def classify(rows: list[dict[str, Any]]) -> tuple[str, str]:
    if any(row["status"] == "HARNESS_FAILURE" or not row["completion_rate_eligible"] for row in rows):
        return "HARNESS_FAILURE", "A preflight-passing scored trajectory did not produce a terminal response or encountered a harness failure."
    for condition in CONDITIONS:
        for name in d19.REPOS:
            if len(signatures([r for r in rows if r["condition"] == condition and r["fixture"] == name])) != 1:
                return "MODEL_INSTABILITY", f"{name} {condition} split across its fixed two repetitions; no additional repetition was run."
    by = lambda c, n: [r["score"] for r in rows if r["condition"] == c and r["fixture"] == n]
    a, b = CONDITIONS
    b_exact = {n: all(s["workload_set_correct"] for s in by(b, n)) for n in d19.REPOS}
    b_third = {n: sum(s["third_party_infrastructure_as_workload_false_positives"] for s in by(b, n)) for n in d19.REPOS}
    b_fabricated = sum(s["fabricated_workloads"] for n in d19.REPOS for s in by(b, n))
    b_missed = sum(s["missed_workloads"] for n in d19.REPOS for s in by(b, n))
    new_harm = any(s["fabricated_workloads"] or s["missed_workloads"] for n in d19.REPOS for s in by(b, n) if s["workload_set_correct"] is False and n == "repo-03")
    if all(b_exact.values()) and not b_fabricated and not b_missed:
        return "WORKLOAD_BOUNDARY_CRITERION_GENERALIZES", "B corrected repo-01, repo-02, and repo-04 while preserving all three repo-03 workloads, with no fabricated or missed workloads."
    if new_harm:
        return "BOUNDARY_CRITERION_OVERGENERALIZES", "B introduced a fabricated or missed workload in the repo-03 regression control."
    if b_exact["repo-02"] and b_exact["repo-04"] and b_exact["repo-03"] and not b_exact["repo-01"] and b_third["repo-02"] == 0 and b_third["repo-04"] == 0:
        return "THIRD_PARTY_EXCLUSION_IMPROVES_ONLY", "B excluded third-party infrastructure in repo-02 and repo-04 and preserved repo-03, but did not correct repo-01's module/aggregator boundary."
    if b_exact["repo-02"] and b_exact["repo-04"] and b_exact["repo-03"] and not b_exact["repo-01"]:
        return "MODULE_BOUNDARY_GAP_REMAINS", "B preserved repo-03 and improved the external-dependency cases, but repo-01's module/aggregator boundary remained incorrect."
    return "INCONCLUSIVE", "The fixed stable matrix did not meet the specified generalization, third-party-only, module-gap, or overgeneralization conditions."


def markdown(report: dict[str, Any]) -> str:
    lines = ["# D20 — Seed Workload Boundary Criterion Probe", "", "## Classification", "", f"`{report['classification']}` — {report['classification_rationale']}", "", "## A/B results", "", "| Repository | A exact / P / R / fabricated / missed | B exact / P / R / fabricated / missed | B third-party / module FP | B external / controller / semantic YAML / contract |", "|---|---|---|---|---|"]
    a, b = CONDITIONS
    for name in d19.REPOS:
        av, bv = report["summary"][a][name], report["summary"][b][name]
        lines.append(f"| {name} | {av['workload_set_correct']}/2 · {av['workload_precision']:.2f} · {av['workload_recall']:.2f} · {av['fabricated_workloads']} · {av['missed_workloads']} | {bv['workload_set_correct']}/2 · {bv['workload_precision']:.2f} · {bv['workload_recall']:.2f} · {bv['fabricated_workloads']} · {bv['missed_workloads']} | {bv['third_party_infrastructure_as_workload_false_positives']} / {bv['module_as_workload_false_positives'] + bv['shared_library_false_positives']} | {bv['external_dependency_classification_correct']}/2 · {bv['controller_correct']}/2 · {bv['semantic_yaml_correctness']}/2 · {bv['exact_output_contract_adherence']}/2 |")
    p = report["primary_comparison"]
    lines += ["", "## Primary causal metric", "", f"- Exact workload-boundary accuracy: A {p['A_exact_workload_boundary']}/8 → B {p['B_exact_workload_boundary']}/8 ({p['delta']:+d}).", f"- Fabricated workloads: A {p['A_fabricated_workloads']} → B {p['B_fabricated_workloads']} ({p['fabricated_delta']:+d}).", f"- Repo-03 regression control: A {p['repo03_A_exact']}/2, B {p['repo03_B_exact']}/2.", f"- Controller correctness after boundary correction: A {p['A_controller_correct']}/8, B {p['B_controller_correct']}/8. This is reported separately and is not attributed to the boundary criterion unless boundary correction enabled it.", "", "## Evidence audit", "", "- A/B frozen evidence bytes are identical; the common Deployment criterion is byte-identical; the seed criterion is present only in B.", "- Frozen snapshot hashes and ground-truth bytes match D19 baseline records; all evidence is free of workload/controller conclusions.", "- Eight condition-specific preflights passed before the 16 scored runs; each checked isolated startup, input readiness, terminal response, evidence readability, and snapshot stability.", "- The production Skill, extractor, frozen D19-F evidence, snapshots, ground truth, and validated Deployment criterion were not modified.", "", "## Fixed-run rule", "", "- Exactly 16 scored runs were executed: A×2 and B×2 for each repository. Fixed two-run splits are recorded as `MODEL_INSTABILITY`; no extra repetitions were run.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="D20 seed workload-boundary criterion probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d20-seed-workload-boundary-criterion-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    frozen_path, truth_path, audit_path = D19F_RUN / "regenerated-evidence.json", D19_BASELINE / "ground-truth.json", D19_BASELINE / "sanitization-audit.json"
    if not all(path.is_file() for path in (frozen_path, truth_path, audit_path, PRIOR_PREFLIGHT)):
        raise FileNotFoundError("D20 requires frozen D19-F evidence, D19 baseline truth/audit, and the validated preflight")
    facts = json.loads(frozen_path.read_text(encoding="utf-8"))
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    targets = {name: d19.SNAPSHOT_ROOT / name for name in d19.REPOS}
    forbidden = re.compile(r"(?i)(is_workload|not_workload|independent_lifecycle|deployable|controller|microservice|monolith|workload_count|expected topology)")
    evidence_audit = {name: {"snapshot_matches_d19": hashlib.sha256(json.dumps(base.snapshot(targets[name]), sort_keys=True).encode()).hexdigest() == audit[name]["sanitized_snapshot_sha256"], "evidence_readable": bool(facts.get(name)), "evidence_source_paths_present": all((targets[name] / source).is_file() for fact in facts[name] for source in fact.get("sources", []) if isinstance(source, str)), "no_workload_or_controller_conclusions": not any(forbidden.search(json.dumps(fact)) for fact in facts[name]), "snapshot_leakage_absent": not d19.content_leaks(targets[name])} for name in d19.REPOS}
    prompts = {condition: {name: prompt(condition, targets[name], facts[name]) for name in d19.REPOS} for condition in CONDITIONS}
    prompt_audit = {"evidence_byte_identical": all(d15.render_evidence(facts[n]).encode() in prompts[CONDITIONS[0]][n].encode() and d15.render_evidence(facts[n]).encode() in prompts[CONDITIONS[1]][n].encode() for n in d19.REPOS), "deployment_criterion_identical": all(prompts[CONDITIONS[0]][n].count(DEPLOYMENT_CRITERION) == 1 and prompts[CONDITIONS[1]][n].count(DEPLOYMENT_CRITERION) == 1 for n in d19.REPOS), "seed_only_in_B": all(WORKLOAD_BOUNDARY_CRITERION not in prompts[CONDITIONS[0]][n] and prompts[CONDITIONS[1]][n].count(WORKLOAD_BOUNDARY_CRITERION) == 1 for n in d19.REPOS), "ground_truth_sha256_matches_d19": sha(truth_path) == sha(D19_BASELINE / "ground-truth.json")}
    write(run_root / "frozen-evidence.json", facts); write(run_root / "ground-truth.json", truth); write(run_root / "evidence-audit.json", {"repository_checks": evidence_audit, "condition_checks": prompt_audit, "frozen_evidence_sha256": sha(frozen_path), "ground_truth_sha256": sha(truth_path)})
    if not all(all(values.values()) for values in evidence_audit.values()) or not all(prompt_audit.values()):
        report = {"probe": "D20-seed-workload-boundary-criterion", "classification": "HARNESS_FAILURE", "classification_rationale": "Frozen-evidence, snapshot, ground-truth, or A/B isolation audit failed before preflight.", "summary": {}}
        write(run_root / "run-summary.json", report); (run_root / "D20-REPORT.md").write_text("# D20 — Seed Workload Boundary Criterion Probe\n\n`HARNESS_FAILURE`\n", encoding="utf-8"); return 2
    preflights = [preflight(c, n, targets[n], facts[n], run_root, args) for c in CONDITIONS for n in d19.REPOS]
    write(run_root / "preflight-summary.json", {"probe": "D20-harness-preflight", "model": MODEL, "gate": "All eight condition-specific preflights must pass before any scored trajectory starts.", "results": preflights, "passed": all(r["status"] == "PASS" for r in preflights)})
    if not all(r["status"] == "PASS" for r in preflights):
        report = {"probe": "D20-seed-workload-boundary-criterion", "classification": "HARNESS_FAILURE", "classification_rationale": "A condition-specific preflight failed; no scored trajectory was started.", "preflight": preflights, "runs": [], "summary": {}, "isolation": {"scored_runs": 0}}
        write(run_root / "run-summary.json", report); (run_root / "D20-REPORT.md").write_text("# D20 — Seed Workload Boundary Criterion Probe\n\n`HARNESS_FAILURE`\n", encoding="utf-8"); print(json.dumps({"run_root": str(run_root), "classification": "HARNESS_FAILURE"})); return 2
    rows = [run_one(c, n, r, targets[n], facts[n], truth[n], run_root, args) for c in CONDITIONS for n in d19.REPOS for r in range(1, 3)]
    grouped = {c: {n: summarize([r for r in rows if r["condition"] == c and r["fixture"] == n]) for n in d19.REPOS} for c in CONDITIONS}
    a, b = CONDITIONS
    primary = {"A_exact_workload_boundary": sum(grouped[a][n]["workload_set_correct"] for n in d19.REPOS), "B_exact_workload_boundary": sum(grouped[b][n]["workload_set_correct"] for n in d19.REPOS), "A_fabricated_workloads": sum(grouped[a][n]["fabricated_workloads"] for n in d19.REPOS), "B_fabricated_workloads": sum(grouped[b][n]["fabricated_workloads"] for n in d19.REPOS), "repo03_A_exact": grouped[a]["repo-03"]["workload_set_correct"], "repo03_B_exact": grouped[b]["repo-03"]["workload_set_correct"], "A_controller_correct": sum(grouped[a][n]["controller_correct"] for n in d19.REPOS), "B_controller_correct": sum(grouped[b][n]["controller_correct"] for n in d19.REPOS)}
    primary["delta"] = primary["B_exact_workload_boundary"] - primary["A_exact_workload_boundary"]; primary["fabricated_delta"] = primary["B_fabricated_workloads"] - primary["A_fabricated_workloads"]
    classification, rationale = classify(rows)
    report = {"probe": "D20-seed-workload-boundary-criterion", "model": MODEL, "conditions": {a: "Frozen D19-F evidence plus the validated Deployment criterion", b: "Exactly the same frozen D19-F evidence plus the validated Deployment criterion and the exact Seed Workload Boundary Criterion"}, "seed_deployment_criterion": DEPLOYMENT_CRITERION, "seed_workload_boundary_criterion": WORKLOAD_BOUNDARY_CRITERION, "evidence_audit": "evidence-audit.json", "preflight": preflights, "runs": rows, "summary": grouped, "primary_comparison": primary, "classification": classification, "classification_rationale": rationale, "isolation": {"production_skill_modified": False, "structured_evidence_extractor_modified": False, "validated_deployment_criterion_modified": False, "frozen_evidence_modified": False, "snapshots_modified": False, "ground_truth_modified": False, "scored_runs": len(rows)}}
    write(run_root / "run-summary.json", report); (run_root / "D20-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification, "scored_runs": len(rows)})); return 0


if __name__ == "__main__":
    raise SystemExit(main())
