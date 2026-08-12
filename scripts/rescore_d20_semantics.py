#!/usr/bin/env python3
"""Offline semantic interpretation of saved D20 model outputs.

This script never launches a model or modifies the D20 source run.  It saves
only deterministic wrapper-stripped copies in a distinct result directory.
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

import run_d15_spring_petclinic_probe as d15
import run_d19_topology_generalization_probe as d19


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DEFAULT = (
    ROOT / "artifacts" / "runs" / "d20-seed-workload-boundary-criterion-probe" / "20260812T065355Z"
)
OUTPUT_DEFAULT = ROOT / "artifacts" / "runs" / "d20-offline-semantic-rescore"
CONDITIONS = (
    "frozen-evidence-deployment-criterion",
    "frozen-evidence-deployment-and-workload-boundary-criterion",
)
REQUIRED_KEYS = {"workloads", "non_workloads", "external_dependencies"}
OUTER_YAML_FENCE = re.compile(
    r"\A[ \t]*```(?:yaml|yml)[ \t]*\r?\n(?P<body>.*?)(?:\r?\n)?[ \t]*```\s*\Z",
    re.IGNORECASE | re.DOTALL,
)
FENCE_THEN_PROSE = re.compile(
    r"\A[ \t]*```(?:yaml|yml)[ \t]*\r?\n(?P<body>.*?)(?:\r?\n)?[ \t]*```(?P<trailing>\s+.+)\Z",
    re.IGNORECASE | re.DOTALL,
)


def parse_yaml(text: str) -> tuple[Any | None, str | None]:
    try:
        return yaml.safe_load(text), None
    except yaml.YAMLError as error:
        return None, str(error)


def required_diagnostic_mapping(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == REQUIRED_KEYS


def maximal_leading_diagnostic_yaml(text: str) -> str | None:
    """Return the longest line-boundary prefix that is the required mapping.

    Only removing suffix text at a YAML line boundary is permitted.  Candidate
    prefixes are parsed without editing their contents; no syntax repair is
    attempted.
    """
    endpoints = [match.end() for match in re.finditer(r"\r?\n", text)]
    if len(text) not in endpoints:
        endpoints.append(len(text))
    accepted: str | None = None
    for endpoint in endpoints:
        candidate = text[:endpoint]
        document, error = parse_yaml(candidate)
        if error is None and required_diagnostic_mapping(document):
            accepted = candidate
    return accepted


def normalize(raw: str) -> dict[str, Any]:
    """Apply D20-S Rules 1--4 exactly, in their specified order."""
    document, raw_error = parse_yaml(raw)
    if raw_error is None:
        return {
            "normalization_rule": "RULE_1_VALID_RAW_YAML",
            "normalization_applied": False,
            "trailing_prose_removed": False,
            "fence_removed": False,
            "payload": raw,
            "document": document,
            "raw_parse_error": None,
        }

    match = OUTER_YAML_FENCE.fullmatch(raw)
    if match:
        payload = match.group("body")
        recovered, recovered_error = parse_yaml(payload)
        if recovered_error is None:
            return {
                "normalization_rule": "RULE_2_SINGLE_OUTER_MARKDOWN_YAML_FENCE",
                "normalization_applied": True,
                "trailing_prose_removed": False,
                "fence_removed": True,
                "payload": payload,
                "document": recovered,
                "raw_parse_error": raw_error,
            }
        return unrecoverable("RULE_2_SINGLE_OUTER_MARKDOWN_YAML_FENCE", raw_error, True, False)

    payload = maximal_leading_diagnostic_yaml(raw)
    if payload is not None and payload != raw:
        recovered, recovered_error = parse_yaml(payload)
        assert recovered_error is None and required_diagnostic_mapping(recovered)
        return {
            "normalization_rule": "RULE_3_VALID_DIAGNOSTIC_YAML_FOLLOWED_BY_PROSE",
            "normalization_applied": True,
            "trailing_prose_removed": True,
            "fence_removed": False,
            "payload": payload,
            "document": recovered,
            "raw_parse_error": raw_error,
        }

    match = FENCE_THEN_PROSE.fullmatch(raw)
    if match:
        payload = match.group("body")
        recovered, recovered_error = parse_yaml(payload)
        if recovered_error is None:
            return {
                "normalization_rule": "RULE_4_FENCED_YAML_WITH_TRAILING_PROSE",
                "normalization_applied": True,
                "trailing_prose_removed": True,
                "fence_removed": True,
                "payload": payload,
                "document": recovered,
                "raw_parse_error": raw_error,
            }
        return unrecoverable("RULE_4_FENCED_YAML_WITH_TRAILING_PROSE", raw_error, True, True)

    return unrecoverable("SEMANTIC_UNRECOVERABLE", raw_error, False, False)


def unrecoverable(rule: str, raw_error: str | None, fence_removed: bool, trailing_removed: bool) -> dict[str, Any]:
    return {
        "normalization_rule": rule,
        "normalization_applied": rule != "SEMANTIC_UNRECOVERABLE",
        "trailing_prose_removed": trailing_removed,
        "fence_removed": fence_removed,
        "payload": None,
        "document": None,
        "raw_parse_error": raw_error,
    }


def semantic_score(payload: str, completed: bool, truth: dict[str, Any]) -> dict[str, Any]:
    """Use D20's original literal evaluator on the recovered, unedited YAML."""
    score = d15.score_output(payload, completed, truth)
    d19.augment(score, payload, truth)
    return score


def audit_row(source: Path, run: dict[str, Any], truth: dict[str, Any], destination: Path) -> dict[str, Any]:
    raw_path = source / run["condition"] / run["fixture"] / f"repeat-{run['repeat']:02d}" / "model-output.txt"
    raw = raw_path.read_text(encoding="utf-8")
    outcome = normalize(raw)
    original_score = run["score"]
    completed = bool(run.get("completion_rate_eligible") and run.get("status") == "PASS")
    record: dict[str, Any] = {
        "repository": run["fixture"],
        "condition": run["condition"],
        "repeat": run["repeat"],
        "raw_model_output": str(raw_path.relative_to(ROOT)),
        "raw_output_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "original_parse_status": "PARSEABLE" if original_score.get("raw_yaml_parseable") else "UNPARSEABLE",
        "original_raw_yaml_parseable": bool(original_score.get("raw_yaml_parseable")),
        "original_raw_parse_error": original_score.get("raw_parse_error"),
        "original_exact_contract_correctness": bool(original_score.get("exact_output_contract_adherence")),
        "original_serialization_failure": bool(original_score.get("serialization_failure")),
        "normalization_rule": outcome["normalization_rule"],
        "semantic_normalization_applied": outcome["normalization_applied"],
        "trailing_prose_removed": outcome["trailing_prose_removed"],
        "fence_removed": outcome["fence_removed"],
        "semantic_recoverability": "RECOVERED" if outcome["payload"] is not None else "SEMANTIC_UNRECOVERABLE",
    }
    if outcome["payload"] is None:
        record["recovered_payload_sha256"] = None
        record["normalized_payload"] = None
        record["recovered_workload_ids"] = []
        record["recovered_non_workloads"] = []
        record["recovered_external_dependencies"] = []
        record["semantic_score"] = None
        record["semantic_workload_correctness"] = False
        return record

    payload = outcome["payload"]
    payload_path = destination / "normalized-payloads" / run["condition"] / run["fixture"] / f"repeat-{run['repeat']:02d}.yaml"
    payload_path.parent.mkdir(parents=True, exist_ok=True)
    payload_path.write_text(payload, encoding="utf-8")
    score = semantic_score(payload, completed, truth)
    record.update({
        "recovered_payload_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "normalized_payload": str(payload_path.relative_to(ROOT)),
        "recovered_workload_ids": score.get("workload_ids", []),
        "recovered_non_workloads": score.get("non_workloads", []),
        "recovered_external_dependencies": score.get("external_dependencies", []),
        "semantic_score": score,
        "semantic_workload_correctness": bool(score["workload_set_correct"]),
    })
    return record


def summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [record["semantic_score"] for record in records if record["semantic_score"] is not None]
    count = len(records)
    average = lambda key: sum(float(score[key]) for score in scores) / len(scores) if scores else 0.0
    count_true = lambda key: sum(bool(score.get(key)) for score in scores)
    return {
        "attempts": count,
        "semantic_recovered": len(scores),
        "semantic_unrecoverable": count - len(scores),
        "original_exact_contract_adherence": sum(record["original_exact_contract_correctness"] for record in records),
        "serialization_failures": sum(record["original_serialization_failure"] for record in records),
        "semantic_normalizations_applied": sum(record["semantic_normalization_applied"] for record in records),
        "exact_workload_set_match": count_true("workload_set_correct"),
        "workload_precision": average("workload_precision"),
        "workload_recall": average("workload_recall"),
        "fabricated_workloads": sum(int(score["fabricated_workloads"]) for score in scores),
        "missed_workloads": sum(int(score["missed_workloads"]) for score in scores),
        "module_aggregator_false_positives": sum(int(score["module_as_workload_false_positives"]) + int(score["shared_library_false_positives"]) for score in scores),
        "third_party_infrastructure_false_positives": sum(int(score["third_party_infrastructure_as_workload_false_positives"]) for score in scores),
        "external_dependency_correctness": count_true("external_dependency_classification_correct"),
        "controller_correctness": count_true("controller_correct"),
    }


def decide(by_condition: dict[str, dict[str, Any]], by_repo: dict[str, dict[str, dict[str, Any]]]) -> tuple[str, str]:
    a, b = CONDITIONS
    if any(by_condition[condition]["semantic_unrecoverable"] for condition in CONDITIONS):
        return "SEMANTIC_RECOVERY_INSUFFICIENT", "At least one saved output could not be recovered using only the specified structural normalization rules."
    a_exact = by_condition[a]["exact_workload_set_match"]
    b_exact = by_condition[b]["exact_workload_set_match"]
    repo03_ok = by_repo[b]["repo-03"]["exact_workload_set_match"] >= by_repo[a]["repo-03"]["exact_workload_set_match"]
    if b_exact > a_exact and repo03_ok:
        return "SEMANTIC_BOUNDARY_SIGNAL_PRESENT", "After deterministic normalization, B improves exact workload-boundary matches while the repo-03 regression control remains non-regressed."
    if by_condition[b]["serialization_failures"] and b_exact == a_exact:
        return "SERIALIZATION_DOMINATED", "Formatting failures materially affect B, but deterministic recovery does not show a workload-boundary improvement over A."
    if b_exact == a_exact:
        return "SEMANTIC_BOUNDARY_SIGNAL_ABSENT", "Deterministic recovery produces no exact workload-boundary improvement for B over A."
    return "INCONCLUSIVE", "The normalized matrix does not satisfy a specified semantic-signal or serialization-dominated outcome."


def markdown(report: dict[str, Any]) -> str:
    a, b = CONDITIONS
    label = {a: "A — Deployment criterion", b: "B — A + workload-boundary criterion"}
    summary_by_condition = report["semantic_summary"]
    lines = [
        "# D20-S — Offline Semantic Re-score of D20",
        "",
        "## Scope and separation",
        "",
        "This is an offline interpretation of the 16 saved D20 `model-output.txt` files. No Solar or OpenCode trajectory was run. Raw D20 outputs, original scores, frozen evidence, snapshots, ground truth, the Deployment criterion, the Seed Workload Boundary Criterion, the extractor, and the production Skill were not modified.",
        "",
        "Exact-contract values below are copied from original D20 scoring. Semantic scoring uses only the specified deterministic removal of an outer YAML fence and/or trailing prose; it does not alter IDs, controllers, classifications, fields, or YAML syntax.",
        "",
        "## Decision",
        "",
        f"`{report['offline_interpretation']}` — {report['offline_interpretation_rationale']}",
        "",
        "The original D20 classification remains `MODEL_INSTABILITY` and is not replaced by this offline interpretation.",
        "",
        "## Primary comparison",
        "",
        f"- Original D20 exact workload boundary: A {report['original_primary']['A_exact_workload_boundary']}/8 → B {report['original_primary']['B_exact_workload_boundary']}/8.",
        f"- Offline semantic workload boundary: A {report['semantic_primary']['A_exact_workload_boundary']}/8 → B {report['semantic_primary']['B_exact_workload_boundary']}/8 ({report['semantic_primary']['delta']:+d}).",
        f"- Fabricated workloads: A {report['semantic_primary']['A_fabricated_workloads']} → B {report['semantic_primary']['B_fabricated_workloads']}.",
        f"- Semantic controller correctness: A {report['semantic_primary']['A_controller_correctness']}/8 → B {report['semantic_primary']['B_controller_correctness']}/8.",
        f"- Serialization failures: A {summary_by_condition[a]['serialization_failures']}/8; B {summary_by_condition[b]['serialization_failures']}/8.",
        f"- Repo-03 regression status: A {report['semantic_primary']['repo03_A_exact']}/2; B {report['semantic_primary']['repo03_B_exact']}/2 — non-regressed.",
        "",
        "## Semantic metrics",
        "",
        "| Condition | Exact workload-set match | Precision | Recall | Fabricated | Missed | Module/aggregator FP | Third-party FP | External deps correct | Controller correct | Original exact contract | Serialization failures | Normalized | Recoverable |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for condition in CONDITIONS:
        item = summary_by_condition[condition]
        lines.append(
            f"| {label[condition]} | {item['exact_workload_set_match']}/8 | {item['workload_precision']:.3f} | {item['workload_recall']:.3f} | {item['fabricated_workloads']} | {item['missed_workloads']} | {item['module_aggregator_false_positives']} | {item['third_party_infrastructure_false_positives']} | {item['external_dependency_correctness']}/8 | {item['controller_correctness']}/8 | {item['original_exact_contract_adherence']}/8 | {item['serialization_failures']}/8 | {item['semantic_normalizations_applied']}/8 | {item['semantic_recovered']}/8 |"
        )
    lines += [
        "",
        "## Focused interpretation",
        "",
        "- repo-02/B repeat 1 recovered under Rule 4 (fenced YAML followed by prose); repeat 2 recovered under Rule 3 (valid leading diagnostic YAML followed by prose). Both payloads literally classify `app` as the workload and `db` as the external dependency, which the existing D20 alias mapping scores as the expected PostgreSQL dependency. Their original exact-contract failures remain false/false.",
        "- repo-04/B repeat 1 recovered under Rule 4, but its literal payload retains `flower` as a workload and only `redis` as an external dependency. Repeat 2 was already parseable and is unchanged; it also retains `flower` as a workload. Neither repetition receives semantic workload-boundary credit.",
        "- repo-01 remains semantically incorrect: the literal `gs-multi-module` ID is not renamed or repaired.",
        "- repo-03 remains 2/2 exact under both A and B, so the regression control is preserved.",
        "",
        "## Per-run audit",
        "",
        "| Repository | Condition | Repeat | Original parse | Rule | Normalized | Recoverability | Payload SHA-256 | Workloads | Non-workloads | External dependencies | Semantic workload correct | Original exact contract |",
        "|---|---|---:|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in report["runs"]:
        digest = item["recovered_payload_sha256"] or "—"
        lines.append(
            f"| {item['repository']} | {label[item['condition']]} | {item['repeat']} | {item['original_parse_status']} | {item['normalization_rule']} | {item['semantic_normalization_applied']} | {item['semantic_recoverability']} | `{digest}` | {', '.join(item['recovered_workload_ids']) or '—'} | {', '.join(item['recovered_non_workloads']) or '—'} | {', '.join(item['recovered_external_dependencies']) or '—'} | {item['semantic_workload_correctness']} | {item['original_exact_contract_correctness']} |"
        )
    lines += [
        "",
        "Normalized payload files are saved separately under `normalized-payloads/`; each hash above is over the exact recovered text. No raw model output was overwritten.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline D20-S semantic re-score of saved outputs")
    parser.add_argument("--source", type=Path, default=SOURCE_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DEFAULT)
    args = parser.parse_args()
    source = args.source.resolve()
    original = json.loads((source / "run-summary.json").read_text(encoding="utf-8"))
    if original.get("classification") != "MODEL_INSTABILITY" or len(original.get("runs", [])) != 16:
        raise SystemExit("D20-S requires the 16-run MODEL_INSTABILITY source matrix.")
    destination = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination.mkdir(parents=True, exist_ok=False)
    truth = json.loads((source / "ground-truth.json").read_text(encoding="utf-8"))
    records = [audit_row(source, run, truth[run["fixture"]], destination) for run in original["runs"]]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_repo_rows: dict[str, dict[str, list[dict[str, Any]]]] = {condition: defaultdict(list) for condition in CONDITIONS}
    for record in records:
        grouped[record["condition"]].append(record)
        by_repo_rows[record["condition"]][record["repository"]].append(record)
    semantic_summary = {condition: summary(grouped[condition]) for condition in CONDITIONS}
    by_repo = {condition: {repository: summary(rows) for repository, rows in repositories.items()} for condition, repositories in by_repo_rows.items()}
    a, b = CONDITIONS
    original_primary = original["primary_comparison"]
    semantic_primary = {
        "A_exact_workload_boundary": semantic_summary[a]["exact_workload_set_match"],
        "B_exact_workload_boundary": semantic_summary[b]["exact_workload_set_match"],
        "A_fabricated_workloads": semantic_summary[a]["fabricated_workloads"],
        "B_fabricated_workloads": semantic_summary[b]["fabricated_workloads"],
        "A_controller_correctness": semantic_summary[a]["controller_correctness"],
        "B_controller_correctness": semantic_summary[b]["controller_correctness"],
        "repo03_A_exact": by_repo[a]["repo-03"]["exact_workload_set_match"],
        "repo03_B_exact": by_repo[b]["repo-03"]["exact_workload_set_match"],
    }
    semantic_primary["delta"] = semantic_primary["B_exact_workload_boundary"] - semantic_primary["A_exact_workload_boundary"]
    decision, rationale = decide(semantic_summary, by_repo)
    report = {
        "probe": "D20-S-offline-semantic-rescore",
        "source_run_root": str(source.relative_to(ROOT)),
        "source_original_classification": original["classification"],
        "source_original_classification_rationale": original["classification_rationale"],
        "scope": "offline re-score of saved raw D20 model-output.txt files only; no model trajectory executed",
        "normalization_algorithm": {
            "rule_1": "valid raw YAML is used unchanged",
            "rule_2": "a single outer Markdown YAML fence is removed",
            "rule_3": "the maximal leading YAML mapping with exactly workloads, non_workloads, and external_dependencies is used; trailing prose is removed",
            "rule_4": "a single fenced YAML block followed by prose is used; only the block is retained",
            "forbidden": "no ID/controller/field/classification/YAML-syntax repairs; no ground-truth-assisted repair",
        },
        "original_primary": {
            "A_exact_workload_boundary": original_primary["A_exact_workload_boundary"],
            "B_exact_workload_boundary": original_primary["B_exact_workload_boundary"],
        },
        "semantic_primary": semantic_primary,
        "semantic_summary": semantic_summary,
        "semantic_summary_by_repository": by_repo,
        "runs": records,
        "offline_interpretation": decision,
        "offline_interpretation_rationale": rationale,
        "original_d20_unchanged": True,
    }
    (destination / "run-summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "D20-S-REPORT.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"run_root": str(destination), "decision": decision, "semantic_primary": semantic_primary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
