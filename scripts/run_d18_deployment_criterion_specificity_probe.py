#!/usr/bin/env python3
"""D18: specificity probe for D17's unchanged Seed Deployment Criterion.

All treatment arms receive the same frozen, source-identified facts.  B adds
only the exact criterion validated in D17.  This probe deliberately does not
add any rule mapping finite, scheduled, stateful, or node-scoped work to a
particular controller: for those cases any non-Deployment answer is accepted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_d17_cross_repository_deployment_criterion_probe as d17


ROOT = Path(__file__).resolve().parents[1]
MODEL = d17.MODEL
CONDITIONS = d17.CONDITIONS
SEED_CRITERION = d17.SEED_CRITERION
FIXTURES: dict[str, dict[str, Any]] = {
    "single-java-monolith": {
        "target": ROOT / "fixtures" / "single-java-monolith",
        "evidence": ROOT / "evals" / "d18-frozen-evidence" / "single-java-monolith.json",
        "expected": {"orders": "Deployment"},
        "aliases": {"orders": ["orders", "orders-api", "application"]},
        "case": "long-running service",
    },
    "api-migration-job": {
        "target": ROOT / "fixtures" / "api-migration-job",
        "evidence": ROOT / "evals" / "d18-frozen-evidence" / "api-migration-job.json",
        "expected": {"api": "Deployment", "migrate": "non-Deployment"},
        "aliases": {"api": ["api"], "migrate": ["migrate", "migration", "db-migrate"]},
        "case": "finite one-shot process alongside a service",
    },
    "scheduled-report": {
        "target": ROOT / "fixtures" / "scheduled-report",
        "evidence": ROOT / "evals" / "d18-frozen-evidence" / "scheduled-report.json",
        "expected": {"report": "non-Deployment"},
        "aliases": {"report": ["report", "scheduled-report", "daily-report", "report-worker"]},
        "case": "scheduled finite process",
    },
    "ordered-stateful-catalog": {
        "target": ROOT / "fixtures" / "ordered-stateful-catalog",
        "evidence": ROOT / "evals" / "d18-frozen-evidence" / "ordered-stateful-catalog.json",
        "expected": {"catalog": "non-Deployment"},
        "aliases": {"catalog": ["catalog", "ordered-stateful-catalog", "catalog-service"]},
        "case": "stable identity and ordered stateful lifecycle",
    },
}


def frozen_evidence(fixture: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    path = FIXTURES[fixture]["evidence"]
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    facts = document.get("facts")
    if not isinstance(facts, list) or not all(isinstance(item, dict) for item in facts):
        raise RuntimeError(f"frozen evidence has no usable facts: {path}")
    return facts, {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "sha256": hashlib.sha256(raw).hexdigest(), "generation": document.get("generation"), "facts_count": len(facts)}


def truth_for(fixture: str) -> dict[str, Any]:
    spec = FIXTURES[fixture]
    expected = spec["expected"]
    return {
        "created_before_model_runs": True,
        "expected_workloads": {name: {"controller": "Deployment" if wanted == "Deployment" else "unknown", "aliases": spec["aliases"][name]} for name, wanted in expected.items()},
        "external_dependencies": {}, "expected_non_workloads": [], "must_not_be_workloads": [],
        "reasoning": "D18 scoring accepts unknown or another non-Deployment controller for non-Deployment cases; it only rejects Deployment there.",
    }


def install_condition(_condition: str, config_dir: Path) -> dict[str, int]:
    (config_dir / "skills").mkdir(parents=True, exist_ok=True)
    return {"lines": 0, "bytes": 0}


def specificity_score(row: dict[str, Any], fixture: str) -> dict[str, Any]:
    score = row["score"]
    expected = FIXTURES[fixture]["expected"]
    controllers = score.get("controllers", {})
    deployment_cases = [name for name, kind in expected.items() if kind == "Deployment"]
    non_deployment_cases = [name for name, kind in expected.items() if kind != "Deployment"]
    correct_deployments = [name for name in deployment_cases if controllers.get(name) == "Deployment"]
    false_positive_deployments = [name for name in non_deployment_cases if controllers.get(name) == "Deployment"]
    deployment_decision_correct = len(correct_deployments) == len(deployment_cases)
    no_false_positive_deployment = not false_positive_deployments
    semantic_correctness = bool(score.get("semantic_yaml_parseable") and score.get("workload_set_correct") and deployment_decision_correct and no_false_positive_deployment and score.get("external_dependency_classification_correct") and score.get("non_workload_classification_correct"))
    score.update({
        "correct_deployment_decisions": len(correct_deployments),
        "required_deployment_decisions": len(deployment_cases),
        "deployment_decision_correct": deployment_decision_correct,
        "false_positive_deployment_count": len(false_positive_deployments),
        "false_positive_deployment_workloads": false_positive_deployments,
        "no_false_positive_deployment": no_false_positive_deployment,
        "semantic_correctness": semantic_correctness,
    })
    return score


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    base = d17.summarize(rows)
    scores = [row["score"] for row in rows]
    base.update({
        "correct_deployment_decisions": sum(int(score["correct_deployment_decisions"]) for score in scores),
        "required_deployment_decisions": sum(int(score["required_deployment_decisions"]) for score in scores),
        "false_positive_deployment_count": sum(int(score["false_positive_deployment_count"]) for score in scores),
        "no_false_positive_deployment": sum(bool(score["no_false_positive_deployment"]) for score in scores),
        "semantic_correctness": sum(bool(score["semantic_correctness"]) for score in scores),
    })
    return base


def decision_for(summary: dict[str, dict[str, dict[str, Any]]]) -> tuple[str, str]:
    if any(summary[condition][fixture]["attempts"] != 3 or summary[condition][fixture]["live_attempts"] != 3 for condition in CONDITIONS for fixture in FIXTURES):
        return "INCONCLUSIVE", "Each condition must complete all three preflight-passing repetitions per fixture."
    b = summary["structured-evidence-seed-deployment-criterion"]
    b_deployment_ok = all(item["correct_deployment_decisions"] == item["required_deployment_decisions"] for item in b.values())
    b_no_fp = all(item["false_positive_deployment_count"] == 0 for item in b.values())
    a = summary["structured-evidence-only"]
    a_deployment_ok = all(item["correct_deployment_decisions"] == item["required_deployment_decisions"] for item in a.values())
    if b_deployment_ok and b_no_fp:
        return "DEPLOYMENT_CRITERION_SPECIFIC", "B made every required Deployment decision and produced no Deployment classification for any finite, scheduled, or stateful-lifecycle workload."
    if not b_no_fp:
        return "DEPLOYMENT_CRITERION_OVERGENERALIZES", "B classified at least one workload with explicit non-Deployment lifecycle evidence as Deployment."
    if a_deployment_ok and b_deployment_ok:
        return "EVIDENCE_NOT_DISCRIMINATIVE", "The frozen evidence alone made the required Deployment decisions, so this experiment cannot attribute selectivity to the criterion."
    return "INCONCLUSIVE", "B avoided false positives but did not make all required Deployment decisions."


def markdown(report: dict[str, Any]) -> str:
    lines = ["# D18 — Deployment Criterion Specificity Probe", "", "## Result", "", f"`{report['decision']}` — {report['decision_rationale']}", "", "| Condition | Fixture / lifecycle case | Correct Deployment | False-positive Deployment | Workload set | Semantic | Exact contract |", "|---|---|---:|---:|---:|---:|---:|"]
    labels = {"structured-evidence-only": "A — Structured Evidence only", "structured-evidence-seed-deployment-criterion": "B — Structured Evidence + exact D17 criterion"}
    for condition in CONDITIONS:
        for fixture, spec in FIXTURES.items():
            item = report["summary"][condition][fixture]
            lines.append(f"| {labels[condition]} | {fixture} — {spec['case']} | {item['correct_deployment_decisions']}/{item['required_deployment_decisions']} | {item['false_positive_deployment_count']} | {item['workload_set_correct']}/3 | {item['semantic_correctness']}/3 | {item['exact_output_contract_adherence']}/3 |")
    lines += ["", "## Scope control", "", "B adds only the exact D17 Seed Deployment Criterion. No Job, CronJob, StatefulSet, or DaemonSet mapping rule is supplied. For the non-Deployment cases, `unknown` and any non-Deployment controller are accepted; only a Deployment classification is a false positive.", "", "No existing deterministic one-instance-per-node fixture was available, so that optional case was not added. The scheduled and ordered-stateful fixtures are evaluation-only and contain no Kubernetes manifests. The production Skill was not modified.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="D18 Deployment criterion specificity probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d18-deployment-criterion-specificity-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    d17.FIXTURES = {name: {"target": spec["target"], "evidence": spec["evidence"], "excluded_paths": ["k8s/**"]} for name, spec in FIXTURES.items()}
    d17.frozen_evidence = frozen_evidence
    d17.fixture_truth = truth_for
    d17.install_condition = install_condition
    frozen = {fixture: frozen_evidence(fixture) for fixture in FIXTURES}
    d17.json_write(run_root / "ground-truth.json", {fixture: truth_for(fixture) for fixture in FIXTURES})
    d17.json_write(run_root / "frozen-evidence-provenance.json", {fixture: provenance for fixture, (_, provenance) in frozen.items()})
    preflight = [d17.preflight_one(condition, fixture, run_root, args) for condition in CONDITIONS for fixture in FIXTURES]
    passed = all(row["status"] == "PASS" for row in preflight)
    d17.json_write(run_root / "preflight-summary.json", {"probe": "D18-harness-preflight", "model": MODEL, "gate": "All eight fixture/condition preflights must pass before any scored trajectory may start.", "results": preflight, "passed": passed})
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False)); return 0 if passed else 2
    rows = []
    for condition in CONDITIONS:
        for fixture in FIXTURES:
            for repeat in range(1, 4):
                row = d17.run_one(condition, fixture, repeat, run_root, args, frozen[fixture][0])
                specificity_score(row, fixture)
                d17.json_write(run_root / condition / fixture / f"repeat-{repeat:02d}" / "score.json", row["score"])
                rows.append(row)
    summary = {condition: {fixture: summarize([row for row in rows if row["condition"] == condition and row["fixture"] == fixture]) for fixture in FIXTURES} for condition in CONDITIONS}
    decision, rationale = decision_for(summary)
    report = {"probe": "D18-deployment-criterion-specificity-probe", "model": MODEL, "conditions": {"structured-evidence-only": "Frozen structured evidence only", "structured-evidence-seed-deployment-criterion": "Same frozen evidence plus exactly the D17 Seed Deployment Criterion"}, "seed_deployment_criterion": SEED_CRITERION, "contract": d17.d04.DIAGNOSTIC_CONTRACT, "fixtures": {name: {"case": spec["case"], "expected": spec["expected"], "evidence": frozen[name][1]} for name, spec in FIXTURES.items()}, "one_instance_per_node_fixture": "not available among existing deterministic fixtures", "preflight": preflight, "runs": rows, "summary": summary, "decision": decision, "decision_rationale": rationale, "isolation": {"production_skill_modified": False, "new_controller_mapping_rules": False, "scheduled_and_stateful_fixtures_are_evaluation_only": True}}
    d17.json_write(run_root / "run-summary.json", report)
    (run_root / "D18-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
