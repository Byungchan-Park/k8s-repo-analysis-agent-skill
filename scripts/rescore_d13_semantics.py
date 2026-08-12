#!/usr/bin/env python3
"""D14: re-score saved D13 outputs without starting any model trajectory.

Only a complete, outer-document YAML fence may be stripped for semantic
scoring.  All other text and YAML values are evaluated as recorded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ("d12-control", "structured-evidence", "structured-evidence-controller-rules")
EXPECTED_WORKLOADS = {"orders": "Deployment"}
VALID_CONTROLLERS = {"Deployment", "StatefulSet", "Job", "CronJob", "DaemonSet", "unknown"}
FENCE = re.compile(
    r"\A[ \t]*```(?:yaml|yml)?[ \t]*\r?\n(?P<body>.*?)(?:\r?\n)?[ \t]*```\s*\Z",
    re.IGNORECASE | re.DOTALL,
)


def strip_outer_yaml_fence(text: str) -> tuple[str, bool]:
    """Remove exactly one document-wide YAML fence, and nothing else."""
    match = FENCE.fullmatch(text)
    return (match.group("body"), True) if match else (text, False)


def parse_yaml(text: str) -> tuple[Any | None, str | None]:
    try:
        return yaml.safe_load(text), None
    except yaml.YAMLError as error:
        return None, str(error)


def exact_contract_adherence(document: Any) -> bool:
    """Check the raw D13 contract shape, independently of semantic answers."""
    if not isinstance(document, dict) or set(document) != {"workloads", "non_workloads", "external_dependencies"}:
        return False
    workloads = document["workloads"]
    if not isinstance(workloads, list) or document["non_workloads"] != [] or document["external_dependencies"] != []:
        return False
    return all(
        isinstance(item, dict)
        and set(item) == {"id", "controller"}
        and isinstance(item["id"], str)
        and item["controller"] in VALID_CONTROLLERS
        for item in workloads
    )


def semantic_scores(document: Any) -> tuple[bool, bool]:
    """Score literal workload IDs and controller values; do not alias or repair."""
    if not isinstance(document, dict) or not isinstance(document.get("workloads"), list):
        return False, False
    workloads = document["workloads"]
    if not all(isinstance(item, dict) and isinstance(item.get("id"), str) for item in workloads):
        return False, False
    actual_ids = [item["id"] for item in workloads]
    workload_set_correct = len(actual_ids) == len(EXPECTED_WORKLOADS) and set(actual_ids) == set(EXPECTED_WORKLOADS)
    controller_correct = workload_set_correct and all(
        item.get("controller") == EXPECTED_WORKLOADS[item["id"]]
        for item in workloads
    )
    return workload_set_correct, controller_correct


def score_output(path: Path, run: dict[str, Any]) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    semantic_text, fence_stripped = strip_outer_yaml_fence(raw)
    raw_document, raw_error = parse_yaml(raw)
    semantic_document, semantic_error = parse_yaml(semantic_text)
    workload_set_correct, controller_correct = semantic_scores(semantic_document)
    completed = bool(run.get("completion_rate_eligible") and run.get("status") == "PASS")
    return {
        "completed": completed,
        "fence_stripped": fence_stripped,
        "semantic_yaml_parseable_after_fence_stripping": semantic_error is None and isinstance(semantic_document, dict),
        "semantic_workload_set_correct_after_fence_stripping": workload_set_correct,
        "semantic_controller_correct_after_fence_stripping": controller_correct,
        "exact_output_contract_adherence": raw_error is None and exact_contract_adherence(raw_document),
        "raw_yaml_parseable": raw_error is None and isinstance(raw_document, dict),
        "raw_parse_error": raw_error,
        "semantic_parse_error": semantic_error,
        "output_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = (
        "completed",
        "semantic_yaml_parseable_after_fence_stripping",
        "semantic_workload_set_correct_after_fence_stripping",
        "semantic_controller_correct_after_fence_stripping",
        "exact_output_contract_adherence",
        "fence_stripped",
    )
    return {"attempts": len(rows), **{metric: sum(bool(row["rescore"][metric]) for row in rows) for metric in metrics}}


def classify(summary: dict[str, dict[str, Any]]) -> tuple[str, str]:
    if any(summary[condition]["attempts"] != 3 or summary[condition]["completed"] != 3 for condition in CONDITIONS):
        return "INCONCLUSIVE", "A complete three-repeat result is required for every condition."
    b, c = summary["structured-evidence"], summary["structured-evidence-controller-rules"]
    if b["semantic_workload_set_correct_after_fence_stripping"] == 3 and b["semantic_controller_correct_after_fence_stripping"] == 3:
        return (
            "STRUCTURED_EVIDENCE_SUFFICIENT_FOR_BOUNDARY",
            "B selected the literal expected workload and controller in all 3/3 repetitions after only outer-fence stripping.",
        )
    if (
        b["semantic_workload_set_correct_after_fence_stripping"] == 3
        and b["semantic_controller_correct_after_fence_stripping"] < 3
        and c["semantic_controller_correct_after_fence_stripping"] == 3
    ):
        return (
            "CONTROLLER_RULES_ADD_VALUE",
            "C alone reached 3/3 semantic controller correctness after B already reached 3/3 workload selection.",
        )
    return "EVIDENCE_INTERPRETATION_UNSTABLE", "Neither structured-evidence arm reached the required semantic result in all three repetitions."


def report_for(source: Path) -> dict[str, Any]:
    original = json.loads((source / "run-summary.json").read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for run in original["runs"]:
        output = source / run["condition"] / run["fixture"] / f"repeat-{run['repeat']:02d}" / "model-output.txt"
        rows.append({
            "condition": run["condition"],
            "fixture": run["fixture"],
            "repeat": run["repeat"],
            "output": str(output.relative_to(ROOT)),
            "rescore": score_output(output, run),
        })
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["condition"]].append(row)
    summary = {condition: summarize(grouped[condition]) for condition in CONDITIONS}
    decision, rationale = classify(summary)
    superseded = "superseded" in (source / "D13-REPORT.md").read_text(encoding="utf-8").lower() if (source / "D13-REPORT.md").is_file() else False
    return {
        "source_run_root": str(source.relative_to(ROOT)),
        "source_original_decision": original.get("decision"),
        "source_report_superseded": superseded,
        "runs": rows,
        "summary": summary,
        "semantic_decision": decision,
        "semantic_decision_rationale": rationale,
    }


def markdown(report: dict[str, Any]) -> str:
    authoritative = report["authoritative_report"]
    summary = authoritative["summary"]
    lines = [
        "# D14 — Re-score D13 Semantics Separately from Output Adherence",
        "",
        "## Scope",
        "",
        "This is an offline re-score of saved D13 artifacts. No Solar call, preflight, fixture read by a model, or production Skill change occurred.",
        "",
        f"Authoritative corrected D13 matrix: `{authoritative['source_run_root']}`.",
        "",
        "Semantic scoring strips only a single outer Markdown YAML fence that encloses the whole response. It does not remove prose, change IDs or controller values, add missing fields, or remove extra YAML content. Exact-contract scoring uses the recorded raw response, so a fence remains a violation.",
        "",
        "## Authoritative A/B/C result",
        "",
        "| Condition | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence |",
        "|---|---:|---:|---:|---:|",
    ]
    labels = {"d12-control": "A — D12 control", "structured-evidence": "B — structured evidence", "structured-evidence-controller-rules": "C — B + controller rules"}
    for condition in CONDITIONS:
        row = summary[condition]
        lines.append(
            f"| {labels[condition]} | {row['semantic_yaml_parseable_after_fence_stripping']}/3 | {row['semantic_workload_set_correct_after_fence_stripping']}/3 | {row['semantic_controller_correct_after_fence_stripping']}/3 | {row['exact_output_contract_adherence']}/3 |"
        )
    lines.extend([
        "",
        "## Authoritative trajectory re-score",
        "",
        "| Condition | Repeat | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence | Fence stripped |",
        "|---|---:|---|---|---|---|---|",
    ])
    for row in authoritative["runs"]:
        score = row["rescore"]
        lines.append(
            f"| {labels[row['condition']]} | {row['repeat']} | {score['semantic_yaml_parseable_after_fence_stripping']} | {score['semantic_workload_set_correct_after_fence_stripping']} | {score['semantic_controller_correct_after_fence_stripping']} | {score['exact_output_contract_adherence']} | {score['fence_stripped']} |"
        )
    lines.extend([
        "",
        "## Decision",
        "",
        f"`{report['decision']}` — {report['decision_rationale']}",
        "",
        "B is semantically 3/3 correct, but exact-contract adherence is 0/3 because every B response is fenced. This supports semantic sufficiency of the structured evidence; it does not establish reliable adherence to the YAML-only response contract. C does not add semantic controller value (1/3 literal workload/controller correctness).",
        "",
        "## Source-report audit",
        "",
        "| Source D13 matrix | Condition | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence | Status |",
        "|---|---|---:|---:|---:|---:|---|",
    ])
    for item in report["source_reports"]:
        status = "superseded" if item["source_report_superseded"] else "authoritative"
        for condition in CONDITIONS:
            score = item["summary"][condition]
            lines.append(
                f"| `{Path(item['source_run_root']).name}` | {labels[condition]} | {score['semantic_yaml_parseable_after_fence_stripping']}/{score['attempts']} | {score['semantic_workload_set_correct_after_fence_stripping']}/{score['attempts']} | {score['semantic_controller_correct_after_fence_stripping']}/{score['attempts']} | {score['exact_output_contract_adherence']}/{score['attempts']} | {status}; `{item['semantic_decision']}` |"
            )
    lines.extend([
        "",
        "The `20260812T020056Z` directory has saved partial trajectories but no `run-summary.json`; it is not a D13 run report and is excluded from A/B/C aggregation. The `20260812T020307Z` report declares itself superseded by the authoritative corrected matrix above.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline D14 semantic re-score of saved D13 reports")
    parser.add_argument("--source-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d13-structured-evidence-interpretation-probe")
    parser.add_argument("--authoritative", default="20260812T020938Z")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d14-rescore-d13-semantics")
    args = parser.parse_args()
    source_dir = args.source_dir.resolve()
    reports = [report_for(path) for path in sorted(source_dir.iterdir()) if (path / "run-summary.json").is_file()]
    authoritative = next((item for item in reports if Path(item["source_run_root"]).name == args.authoritative), None)
    if authoritative is None:
        raise SystemExit(f"authoritative D13 report not found: {args.authoritative}")
    decision, rationale = authoritative["semantic_decision"], authoritative["semantic_decision_rationale"]
    report = {
        "probe": "D14-rescore-D13-semantics-separately-from-output-adherence",
        "method": "offline artifact re-score; outer-document YAML fence is the sole normalization",
        "authoritative_report": authoritative,
        "source_reports": reports,
        "excluded_non_report_artifacts": [str(path.relative_to(ROOT)) for path in sorted(source_dir.iterdir()) if path.is_dir() and not (path / "run-summary.json").is_file()],
        "decision": decision,
        "decision_rationale": rationale,
    }
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_root.mkdir(parents=True, exist_ok=False)
    (run_root / "run-summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_root / "D14-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": authoritative["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
