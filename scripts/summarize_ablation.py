#!/usr/bin/env python3
"""Aggregate scored trajectories and make the required conservative decision."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


def average(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [row[key] for row in rows if isinstance(row.get(key), (int, float))]
    return round(mean(values), 4) if values else None


def classify(groups: dict[str, list[dict[str, Any]]], live: bool) -> tuple[str, str]:
    required = {"baseline", "minimal", "full"}
    if not live or required - set(groups): return "INCONCLUSIVE", "No complete live Solar Pro 3 comparison is available."
    usable = {name: [r for r in groups[name] if r.get("status") == "PASS" and r.get("eligible_for_accuracy_scoring")] for name in required}
    if any(not usable[name] for name in required): return "INCONCLUSIVE", "At least one condition has no successful live trajectories."
    def quality(name: str) -> float:
        return mean((r["workload_boundary_precision"] + r["workload_boundary_recall"] + r["controller_type_accuracy"]) / 3 for r in usable[name])
    full, minimal, baseline = quality("full"), quality("minimal"), quality("baseline")
    gain = full - minimal
    if full <= minimal + 0.02:
        return "MINIMAL_WINS", f"Minimal matches or exceeds full on boundary/controller quality ({minimal:.3f} vs {full:.3f}) with less Skill context."
    if gain >= 0.15 and full > baseline + 0.10:
        return "KEEP_FULL", f"Full has a repeatable material quality gain over minimal ({gain:.3f}) and baseline."
    if gain > 0.02:
        return "DIET_FULL", f"Full is better than minimal by only {gain:.3f}; ablation evidence does not yet justify all context."
    return "INCONCLUSIVE", "Observed differences are too small for a defensible complexity decision."


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    args = parser.parse_args()
    scores = json.loads((args.runs / "scores.json").read_text(encoding="utf-8"))["scores"]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for score in scores: groups[score["condition"]].append(score)
    live = any((path.parent / "run.json").exists() and json.loads((path.parent / "run.json").read_text(encoding="utf-8")).get("mode") == "live" for path in args.runs.rglob("score.json"))
    metrics = [
        "workload_boundary_precision", "workload_boundary_recall", "controller_type_accuracy",
        "fabricated_workload_count", "missed_workload_count", "external_dependency_classification_accuracy",
        "same_pod_sidecar_misclassification_count", "statefulset_false_positive_count",
        "structured_output_yaml_validation_failure_count", "instruction_violation_count",
        "unsupported_deployment_claim_count", "schema_completion_overreach_count", "execution_time_ms",
    ]
    comparison = {}
    for condition, rows in sorted(groups.items()):
        scored = [row for row in rows if row.get("eligible_for_accuracy_scoring")]
        comparison[condition] = {
            "trajectories": len(rows), "status_counts": {status: sum(r.get("status") == status for r in rows) for status in ("PASS", "FAIL", "UNAVAILABLE")},
            "accuracy_scored_trajectories": len(scored),
            "exact_workload_set_match_rate": average([{"rate": int(r.get("exact_workload_set_match", False))} for r in scored], "rate"),
            **{metric: average(scored, metric) for metric in metrics},
        }
    decision, rationale = classify(groups, live)
    report = {"model": "upstage/solar-pro2", "live_provider_results_present": live, "comparison": comparison, "decision": decision, "decision_rationale": rationale, "limitations": ["Tool-call count, files-read count, token usage, rereads, and progressive-reference loading are null unless OpenCode emits them in retained events.", "Provider-free smoke results validate harness mechanics only and are excluded from the complexity decision.", "Retrieval and scope runs are secondary and are not combined with core boundary scores."]}
    (args.runs / "aggregate-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Solar Pro 3 Skill ablation decision", "", f"Decision: `{decision}`", "", rationale, "", "## Evidence", "", "| Condition | Runs | Exact set match | Boundary precision | Boundary recall | Controller accuracy |", "|---|---:|---:|---:|---:|---:|"]
    for name, row in sorted(comparison.items()): lines.append(f"| {name} | {row['trajectories']} | {row['exact_workload_set_match_rate']} | {row['workload_boundary_precision']} | {row['workload_boundary_recall']} | {row['controller_type_accuracy']} |")
    lines += ["", "## Integrity", "", f"Live provider results present: `{live}`. `PASS`, `FAIL`, and `UNAVAILABLE` are retained per trajectory; no unavailable result is interpreted as a model score.", "", "## Solar Pro 3 observations", "", "The per-run `score.json` files record observed directory/library/dependency promotion, StatefulSet false positives, schema-completion overreach, instruction drift, unknown preservation, and any runtime trace fields OpenCode exposed. Null observability fields are intentionally not estimated."]
    (args.runs / "DECISION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"decision": decision, "report": str(args.runs / "aggregate-report.json")}, ensure_ascii=False))


if __name__ == "__main__": main()
