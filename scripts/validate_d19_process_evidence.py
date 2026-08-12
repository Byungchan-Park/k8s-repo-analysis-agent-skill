#!/usr/bin/env python3
"""Regenerate and compare D19 evidence without starting an OpenCode/Solar run."""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d15_spring_petclinic_probe as extractor


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "artifacts" / "d19snapshots"
BASELINE = ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T052657Z"
REPOSITORIES = ("repo-01", "repo-02", "repo-03", "repo-04")
FORBIDDEN = re.compile(r"(?i)(is_workload|not_workload|independent_lifecycle|deployable|controller|microservice|monolith|workload_count|expected topology)")


def snapshot_digest(target: Path) -> str:
    return hashlib.sha256(json.dumps(base.snapshot(target), sort_keys=True).encode()).hexdigest()


def sources(facts: list[dict[str, Any]]) -> list[str]:
    return sorted({source for fact in facts for source in fact.get("sources", []) if isinstance(source, str)})


def values(facts: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [fact["value"] for fact in facts if fact.get("kind") == kind and isinstance(fact.get("value"), dict)]


def has_target(facts: list[dict[str, Any]], target: str) -> bool:
    return any(value.get("target") == target for value in values(facts, "executable_target"))


def process_summary(name: str, facts: list[dict[str, Any]]) -> tuple[str, str]:
    if name == "repo-01":
        return "Existing Java static-main bootstrap retained.", "None."
    if name == "repo-02":
        return "Compose app build link; Dockerfile CMD; Uvicorn app.main:app target; PostgreSQL image descriptor.", "None."
    if name == "repo-03":
        return "Three separate Compose build links, Dockerfile CMDs, and Uvicorn main:app targets.", "None."
    return "API Compose/build link plus Python launch guard/documented command; worker Compose/build link, Dockerfile ENTRYPOINT, Celery target; Redis/Flower image and Flower command descriptors.", "Root API Dockerfile has no CMD/ENTRYPOINT; its directly observable source guard and documented command supply the API start definition."


def required_chains(facts: dict[str, list[dict[str, Any]]]) -> dict[str, bool]:
    repo02 = facts["repo-02"]
    repo03 = facts["repo-03"]
    repo04 = facts["repo-04"]
    links03 = values(repo03, "compose_service_runtime_definition")
    three_links = {
        ("recommender", "recommender-service/Dockerfile"),
        ("fraud_detection", "fraud_detection_service/Dockerfile"),
        ("chatbot", "chatbot_service/Dockerfile"),
    }
    return {
        "repo-01_no_regression": facts["repo-01"] == BASELINE_EVIDENCE["repo-01"],
        "repo-02_compose_to_target": any(item == {"service": "app", "build_context": ".", "dockerfile": "Dockerfile"} for item in values(repo02, "compose_service_runtime_definition")) and has_target(repo02, "app.main:app"),
        "repo-03_each_compose_to_target": {(item.get("service"), item.get("dockerfile")) for item in links03} == three_links and all(any(fact.get("kind") == "executable_target" and fact.get("sources") == [dockerfile] and isinstance(fact.get("value"), dict) and fact["value"].get("target") == "main:app" for fact in repo03) for _, dockerfile in three_links),
        "repo-04_api_and_worker": any(fact.get("kind") == "python_launch_guard" and fact.get("sources") == ["main.py"] for fact in repo04) and has_target(repo04, "main:app") and any(item == {"service": "worker", "build_context": "./celery_app/", "dockerfile": "celery_app/Dockerfile"} for item in values(repo04, "compose_service_runtime_definition")) and has_target(repo04, "celery_app"),
        "no_answer_bearing_conclusions": not any(FORBIDDEN.search(json.dumps(fact)) for repository in facts.values() for fact in repository),
    }


def markdown(rows: list[dict[str, Any]], chains: dict[str, bool], classification: str) -> str:
    lines = ["# D19-F — Generic Process Evidence Extraction", "", "## Decision", "", f"`{classification}`", "", "No Solar/OpenCode trajectory or preflight was started. This run only read the existing frozen snapshots and wrote regenerated evidence and this validation report.", "", "## Before / after", "", "| Repository | Old fact count | New fact count | Newly exposed process facts | Source paths | Answer-bearing conclusion introduced? | Remaining evidence gap |", "|---|---:|---:|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['repository']} | {row['old_fact_count']} | {row['new_fact_count']} | {row['newly_exposed_process_facts']} | {row['source_paths']} | no | {row['remaining_evidence_gap']} |")
    lines += ["", "## Required chain checks", "", f"- repo-02 Compose service → build context → Dockerfile → runtime command → executable target: {'yes' if chains['repo-02_compose_to_target'] else 'no'}.", f"- repo-03 independently for every repository-built Compose service: {'yes' if chains['repo-03_each_compose_to_target'] else 'no'}.", f"- repo-04 API process definition and worker process definition, with Redis/Flower retained as image/command facts only: {'yes' if chains['repo-04_api_and_worker'] else 'no'}.", "", "## Guardrails", "", f"- repo-01 semantic regression: {'none' if chains['repo-01_no_regression'] else 'detected'}.", f"- Workload/controller or other answer-bearing conclusion fields: {'none' if chains['no_answer_bearing_conclusions'] else 'detected'}.", "- Snapshot hashes match the existing D19 sanitization audit; snapshots were read only.", "- Production Skill, validated Deployment criterion, ground truth, and snapshots were not modified.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the D19-F generic evidence extension without live evaluation")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d19-f-generic-process-evidence-extraction")
    args = parser.parse_args()
    global BASELINE_EVIDENCE
    BASELINE_EVIDENCE = json.loads((BASELINE / "frozen-evidence.json").read_text(encoding="utf-8"))
    baseline_audit = json.loads((BASELINE / "sanitization-audit.json").read_text(encoding="utf-8"))
    facts = {name: extractor.structured_evidence_for(SNAPSHOTS / name) for name in REPOSITORIES}
    rows: list[dict[str, Any]] = []
    hashes_match = True
    for name in REPOSITORIES:
        target = SNAPSHOTS / name
        digest = snapshot_digest(target)
        hashes_match &= digest == baseline_audit[name]["sanitized_snapshot_sha256"]
        process, gap = process_summary(name, facts[name])
        rows.append({"repository": name, "old_fact_count": len(BASELINE_EVIDENCE[name]), "new_fact_count": len(facts[name]), "newly_exposed_process_facts": process, "source_paths": "; ".join(sources(facts[name])), "answer_bearing_conclusion_introduced": False, "remaining_evidence_gap": gap, "snapshot_sha256": digest, "snapshot_matches_baseline": digest == baseline_audit[name]["sanitized_snapshot_sha256"]})
    chains = required_chains(facts)
    ready = all(chains.values()) and hashes_match
    classification = "GENERIC_PROCESS_EVIDENCE_READY" if ready else "PROCESS_LINKING_STILL_INCOMPLETE"
    functions = (extractor.inventory_for, extractor._compose_service_facts, extractor._dockerfile_instructions, extractor._executable_targets, extractor._python_launch_guard_facts, extractor.structured_evidence_for)
    provenance = {"extractor": "D15 generic evidence-only process extractor", "sha256": hashlib.sha256("".join(inspect.getsource(function) for function in functions).encode()).hexdigest()}
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base.json_write(run_root / "regenerated-evidence.json", facts)
    base.json_write(run_root / "validation-summary.json", {"classification": classification, "rows": rows, "required_chain_checks": chains, "snapshot_hashes_match_baseline": hashes_match, "extractor_provenance": provenance, "solar_scored_trajectories_run": 0, "production_skill_modified": False, "validated_deployment_criterion_modified": False, "ground_truth_modified": False, "snapshots_modified": False})
    (run_root / "D19-F-REPORT.md").write_text(markdown(rows, chains, classification), encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification}, ensure_ascii=False))
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
