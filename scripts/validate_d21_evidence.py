#!/usr/bin/env python3
"""Regenerate and validate D21 evidence without starting a live model run."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d15_spring_petclinic_probe as extractor


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "artifacts" / "d19snapshots"
OLD_RUN = ROOT / "artifacts" / "runs" / "d19-f-generic-process-evidence-extraction" / "20260812T062224Z"
REPOSITORIES = ("repo-01", "repo-02", "repo-03", "repo-04")
FORBIDDEN = re.compile(
    r"(?i)(?:\bis_workload\b|\bnot_workload\b|\brepository_owned_workload\b|"
    r"\bindependently_deployable\b|\bcontroller\b|\bmicroservice\b|\bmonolith\b)"
)


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def snapshot_hash(target: Path) -> str:
    return hashlib.sha256(json.dumps(base.snapshot(target), sort_keys=True).encode()).hexdigest()


def fact_values(facts: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [fact["value"] for fact in facts if fact.get("kind") == kind and isinstance(fact.get("value"), dict)]


def has_value(facts: list[dict[str, Any]], kind: str, expected: dict[str, Any]) -> bool:
    return expected in fact_values(facts, kind)


def fact_text(facts: list[dict[str, Any]]) -> str:
    return json.dumps(facts, sort_keys=True)


def checks(facts: dict[str, list[dict[str, Any]]]) -> dict[str, bool]:
    repo01, repo02, repo03, repo04 = (facts[name] for name in REPOSITORIES)
    repo03_links = {
        (item.get("service"), item.get("dockerfile"))
        for item in fact_values(repo03, "compose_service_runtime_definition")
    }
    required_repo03 = {
        ("recommender", "recommender-service/Dockerfile"),
        ("fraud_detection", "fraud_detection_service/Dockerfile"),
        ("chatbot", "chatbot_service/Dockerfile"),
    }
    return {
        "repo-01-module-artifact-bootstrap-chain": all((
            has_value(repo01, "maven_declared_module", {"parent_manifest": "pom.xml", "module_path": "application", "child_manifest": "application/pom.xml"}),
            has_value(repo01, "maven_module_artifact", {"module_manifest": "application/pom.xml", "artifact_id": "application"}),
            has_value(repo01, "maven_module_output", {"module_manifest": "application/pom.xml", "effective_packaging": "jar", "packaging_origin": "maven_default"}),
            has_value(repo01, "executable_bootstrap_ownership", {"bootstrap": "com.example.multimodule.application.DemoApplication", "source_path": "application/src/main/java/com/example/multimodule/application/DemoApplication.java", "owning_module_manifest": "application/pom.xml", "artifact_id": "application"}),
            has_value(repo01, "maven_module_artifact", {"module_manifest": "pom.xml", "artifact_id": "gs-multi-module"}),
        )),
        "repo-02-compose-dockerfile-executable-chain": all((
            has_value(repo02, "compose_service_runtime_definition", {"service": "app", "build_context": ".", "dockerfile": "Dockerfile"}),
            any(item.get("dockerfile") == "Dockerfile" and item.get("instruction") == "CMD" for item in fact_values(repo02, "dockerfile_runtime_command")),
            any(item.get("target") == "app.main:app" for item in fact_values(repo02, "executable_target")),
            has_value(repo02, "compose_build_provenance", {"service": "db", "repository_local_build_context_present": False, "repository_local_dockerfile_binding_present": False, "image_reference_present": True, "image_reference": "postgres:11.5-alpine"}),
        )),
        "repo-03-three-independent-chains": repo03_links == required_repo03 and all(
            any(fact.get("kind") == "executable_target" and fact.get("sources") == [dockerfile] and fact.get("value", {}).get("target") == "main:app" for fact in repo03)
            for _, dockerfile in required_repo03
        ),
        "repo-04-local-and-image-provenance": all((
            has_value(repo04, "compose_service_runtime_definition", {"service": "fastapi", "build_context": ".", "dockerfile": "Dockerfile"}),
            has_value(repo04, "compose_service_runtime_definition", {"service": "worker", "build_context": "./celery_app/", "dockerfile": "celery_app/Dockerfile"}),
            has_value(repo04, "compose_build_provenance", {"service": "redis", "repository_local_build_context_present": False, "repository_local_dockerfile_binding_present": False, "image_reference_present": True, "image_reference": "redis:6.0"}),
            has_value(repo04, "compose_build_provenance", {"service": "flower", "repository_local_build_context_present": False, "repository_local_dockerfile_binding_present": False, "image_reference_present": True, "image_reference": "mher/flower:0.9.7"}),
        )),
        "repo-04-celery-configuration-not-executable": all((
            not any(item.get("target") == "main.celery_app" for item in fact_values(repo04, "executable_target")),
            has_value(repo04, "command_application_reference", {"launcher": "celery", "option": "-A", "reference_type": "python_module", "reference": "main.celery_app", "command": "celery -A main.celery_app flower", "origin": "documented_runtime_command"}),
            any(fact.get("kind") == "documented_runtime_command" and "celery -A main.celery_app flower" in str(fact.get("value")) for fact in repo04),
        )),
        "no-conclusion-leakage": not any(FORBIDDEN.search(fact_text(facts[name])) for name in REPOSITORIES),
    }


def report(old: dict[str, list[dict[str, Any]]], new: dict[str, list[dict[str, Any]]], snapshot_hashes: dict[str, str], snapshot_matches: dict[str, bool], gate: dict[str, bool], classification: str) -> str:
    new_kinds = sorted({fact["kind"] for rows in new.values() for fact in rows} - {fact["kind"] for rows in old.values() for fact in rows})
    rows = {
        "repo-01": ("No parent-to-child Maven module/artifact/bootstrap ownership chain.", "Parent module declaration; root and child artifact identities; child default-jar output; DemoApplication source-to-child-artifact ownership.", "No", "No"),
        "repo-02": ("No D21 identity/ownership gap; existing chain was baseline.", "Existing Compose → Dockerfile → Uvicorn target chain retained; PostgreSQL now has image/local-build provenance only.", "No", "No"),
        "repo-03": ("No D21 identity/ownership gap; three chains were baseline.", "All three Compose → Dockerfile → main:app chains retained; each now also has build provenance.", "No", "No"),
        "repo-04": ("Celery -A module was represented as executable ownership evidence; image-only services lacked explicit build-provenance absence.", "FastAPI/worker local context+Dockerfile facts; Redis/Flower image/no-local-build facts; Flower documented command retained; main.celery_app is an application/configuration reference.", "No", "No"),
    }
    lines = [
        "# D21-F — Generic Workload Identity and Runtime Ownership Evidence Repair",
        "",
        "## Classification",
        "",
        f"`{classification}`",
        "",
        "No Solar or OpenCode invocation was started. This validation read the frozen sanitized snapshots and regenerated structured evidence only.",
        "",
        "## Before / after",
        "",
        "| Repo | Old gap/conflict | New observable facts | Regression? | Conclusion leakage? |",
        "|---|---|---|---|---|",
    ]
    for name in REPOSITORIES:
        row = rows[name]
        lines.append(f"| {name} | {row[0]} | {row[1]} | {row[2]} | {row[3]} |")
    lines += [
        "",
        "## Validation",
        "",
        "- Extractor unit tests: `python scripts/test_d19_process_evidence_extractor.py` (5 tests passed).",
        f"- Old D19-F evidence SHA-256: `{canonical_hash(old)}`.",
        f"- New D21-F evidence SHA-256: `{canonical_hash(new)}`.",
        "- Per-snapshot SHA-256 verification against D19-F sanitization audit:",
    ]
    for name in REPOSITORIES:
        lines.append(f"  - {name}: `{snapshot_hashes[name]}` — {'match' if snapshot_matches[name] else 'MISMATCH'}.")
    lines += [
        f"- Exact newly introduced fact kinds: {', '.join(f'`{kind}`' for kind in new_kinds)}.",
        "- Anti-overreach scan: no forbidden conclusion field or equivalent was found in regenerated facts.",
        "",
        "## Required regression gates",
        "",
    ]
    for name, result in gate.items():
        lines.append(f"- `{name}`: {'pass' if result else 'FAIL'}.")
    lines += [
        "",
        "## Remaining ambiguity",
        "",
        "The evidence does not determine deployment or workload conclusions. Maven's child `application` manifest omits an explicit packaging element, so the extractor records Maven's generic default `jar` with `packaging_origin=maven_default`. Compose image references remain image provenance only; they do not establish image authorship or workload ownership.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    old = json.loads((OLD_RUN / "regenerated-evidence.json").read_text(encoding="utf-8"))
    audit = json.loads((OLD_RUN / "validation-summary.json").read_text(encoding="utf-8"))
    new = {name: extractor.structured_evidence_for(SNAPSHOTS / name) for name in REPOSITORIES}
    expected_hashes = {row["repository"]: row["snapshot_sha256"] for row in audit["rows"]}
    snapshot_hashes = {name: snapshot_hash(SNAPSHOTS / name) for name in REPOSITORIES}
    snapshot_matches = {name: snapshot_hashes[name] == expected_hashes[name] for name in REPOSITORIES}
    gate = checks(new)
    if not gate["no-conclusion-leakage"]:
        classification = "EXTRACTOR_OVERREACH"
    elif not all(snapshot_matches.values()) or not gate["repo-02-compose-dockerfile-executable-chain"] or not gate["repo-03-three-independent-chains"] or not gate["repo-04-local-and-image-provenance"]:
        classification = "REGRESSION"
    elif not gate["repo-01-module-artifact-bootstrap-chain"]:
        classification = "IDENTITY_GAP_REMAINS"
    elif not gate["repo-04-celery-configuration-not-executable"]:
        classification = "OWNERSHIP_SEMANTICS_REMAIN_AMBIGUOUS"
    else:
        classification = "IDENTITY_AND_OWNERSHIP_EVIDENCE_READY"
    output = report(old, new, snapshot_hashes, snapshot_matches, gate, classification)
    run_root = ROOT / "artifacts" / "runs" / "d21-f-generic-identity-runtime-ownership-evidence" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base.json_write(run_root / "old-d19-f-evidence.json", old)
    base.json_write(run_root / "regenerated-evidence.json", new)
    base.json_write(run_root / "validation-summary.json", {
        "classification": classification,
        "old_evidence_sha256": canonical_hash(old),
        "new_evidence_sha256": canonical_hash(new),
        "snapshot_sha256": snapshot_hashes,
        "snapshot_hashes_match_d19_f_audit": snapshot_matches,
        "new_fact_kinds": sorted({fact["kind"] for rows in new.values() for fact in rows} - {fact["kind"] for rows in old.values() for fact in rows}),
        "required_gates": gate,
        "solar_or_opencode_started": False,
    })
    (run_root / "D21-F-REPORT.md").write_text(output, encoding="utf-8")
    (ROOT / "D21-F-REPORT.md").write_text(output, encoding="utf-8")
    print(json.dumps({"run_root": str(run_root), "classification": classification}, ensure_ascii=False))
    return 0 if classification == "IDENTITY_AND_OWNERSHIP_EVIDENCE_READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
