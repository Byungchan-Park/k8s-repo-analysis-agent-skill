#!/usr/bin/env python3
"""D12: deterministic, non-semantic discovery before Solar repository analysis.

The inventory is generated from generic file roles and patterns.  It records
paths and categories only; it neither reads file contents nor identifies a
workload, controller, or Kubernetes boundary.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d11_minimal_exploration_policy_probe as harness


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "single-java-monolith"
MODEL = "upstage/solar-pro2"
CONDITIONS = ("open-exploration", "deterministic-inventory", "minimal-exploration-boundaries")
ROOT_BUILD_FILES = frozenset({
    "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts",
    "package.json", "pnpm-workspace.yaml", "yarn.lock", "cargo.toml", "go.mod",
    "pyproject.toml", "requirements.txt", "gemfile", "composer.json", "mix.exs",
})
ROOT_RUNTIME_FILES = frozenset({
    "procfile", "makefile", "justfile", "package-lock.json", "bun.lockb",
})
ROOT_DOC_NAMES = frozenset({"readme.md", "readme", "readme.txt"})
BOOTSTRAP_NAMES = frozenset({"main.py", "main.go", "main.rs", "manage.py", "wsgi.py", "asgi.py"})
RUNTIME_CONFIG_PREFIXES = ("application.", "application-", "settings.", "config.")
DEPLOYMENT_DESCRIPTOR_NAMES = frozenset({"web.xml", "app.yaml", "serverless.yml", "serverless.yaml"})


def inventory_for(target: Path) -> list[dict[str, str]]:
    """Return generic high-signal candidates without inspecting file content."""
    candidates: dict[str, str] = {}

    def add(path: Path, category: str) -> None:
        if path.is_file() and ".git" not in path.parts:
            candidates.setdefault(path.relative_to(target).as_posix(), category)

    for path in target.iterdir():
        name = path.name.lower()
        if name in ROOT_BUILD_FILES:
            add(path, "root-build-manifest")
        elif name in ROOT_RUNTIME_FILES:
            add(path, "root-runtime-descriptor")
        elif name in ROOT_DOC_NAMES:
            add(path, "root-runtime-documentation")
    for path in target.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        name = path.name.lower()
        relative = path.relative_to(target).as_posix()
        if name in {"dockerfile", "containerfile"} or name.startswith("docker-compose") or name.startswith("compose."):
            add(path, "container-or-process-descriptor")
        elif name.startswith(("entrypoint", "start", "run")) and path.suffix.lower() in {"", ".sh", ".cmd", ".bat", ".ps1"}:
            add(path, "runtime-entrypoint")
        elif name in BOOTSTRAP_NAMES or (path.suffix.lower() in {".java", ".kt"} and name.endswith("application" + path.suffix.lower())):
            add(path, "application-bootstrap")
        elif name.startswith(RUNTIME_CONFIG_PREFIXES) and ("resources/" in relative or "config/" in relative):
            add(path, "runtime-configuration")
        elif name in DEPLOYMENT_DESCRIPTOR_NAMES:
            add(path, "framework-deployment-descriptor")
    return [{"path": path, "category": candidates[path]} for path in sorted(candidates)]


def prompt_for(condition: str, target: Path) -> str:
    context = (
        f"Repository root for this run: {target}. Use repository-relative paths from this directory; "
        "do not access /workspace. "
    )
    if condition == "open-exploration":
        instruction = "Do not use a Skill. Identify the production workload from this repository."
    else:
        inventory = inventory_for(target)
        rendered = "\n".join(f"- {item['path']} ({item['category']})" for item in inventory)
        instruction = (
            "Use this deterministic high-signal file inventory. It was produced mechanically from generic file "
            "roles and does not identify a workload, controller, or Kubernetes boundary. Select and read only "
            "the inventory entries needed to identify the production process; do not scan or guess other paths "
            "unless an inventory entry directly references one.\n\nInventory:\n" + rendered
        )
        if condition == "minimal-exploration-boundaries":
            instruction = "Use the k8s-workload-boundaries-minimal Skill.\n\n" + instruction
    return context + "\n\n" + instruction + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def observed_read_paths(terminal: str) -> list[str]:
    plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", terminal)
    paths = re.findall(r"(?:→|%|⚙)\s*Read\s+([^\r\n]+)", plain, flags=re.IGNORECASE)
    return list(dict.fromkeys(path.strip().strip("`") for path in paths if path.strip()))


def existing_repository_reads(reads: list[str], target: Path) -> list[str]:
    """Keep only successful reads of files beneath the evaluated repository."""
    found: list[str] = []
    for raw in reads:
        parameter = re.search(r'filePath="([^"]+)"', raw)
        candidate = Path(parameter.group(1) if parameter else raw)
        if not candidate.is_absolute():
            candidate = target / candidate
        try:
            relative = candidate.resolve().relative_to(target.resolve())
        except (OSError, ValueError):
            continue
        if candidate.is_file():
            found.append(relative.as_posix())
    return list(dict.fromkeys(found))


def run_one(condition: str, repeat: int, run_root: Path, args: argparse.Namespace, inventory: list[dict[str, str]]) -> dict[str, Any]:
    row = harness.run_one(condition, repeat, run_root, args)
    run_dir = run_root / condition / FIXTURE / f"repeat-{repeat:02d}"
    trace = (run_dir / "terminal.log").read_text(encoding="utf-8")
    reads = existing_repository_reads(observed_read_paths(trace), base.fixture_root(FIXTURE))
    inventory_paths = {item["path"] for item in inventory}
    selected = [path for path in reads if path in inventory_paths]
    unnecessary = [path for path in reads if path not in inventory_paths]
    score_path = run_dir / "score.json"
    score = json.loads(score_path.read_text(encoding="utf-8"))
    score.update({
        "evidence_files_selected_read": selected,
        "evidence_files_selected_read_count": len(selected),
        "unnecessary_reads": unnecessary,
        "unnecessary_read_count": len(unnecessary),
        "failed_reads": score["failed_speculative_reads"],
        "exact_contract_adherence": score["exact_contract"],
    })
    score["discovery_qualified_run"] = bool(score["policy_compliant_run"])
    base.json_write(score_path, score)
    row["score"] = score
    return row


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = ("completed", "exact_contract", "workload_correct", "controller_correct", "reliable_run", "discovery_qualified_run")
    scores = [row["score"] for row in rows]
    return {
        "attempts": len(rows),
        "live_attempts": sum(row["completion_rate_eligible"] for row in rows),
        "evidence_files_selected_read": sum(int(score["evidence_files_selected_read_count"]) for score in scores),
        "unnecessary_reads": sum(int(score["unnecessary_read_count"]) for score in scores),
        "failed_reads": sum(int(score["failed_reads"]) for score in scores),
        "tool_calls": sum(int(row.get("tool_call_count") or 0) for row in rows),
        **{key: sum(bool(score.get(key)) for score in scores) for key in keys},
        "stable": len(rows) == 3 and all(score["discovery_qualified_run"] for score in scores),
    }


def decision_for(results: list[dict[str, Any]]) -> tuple[str, str]:
    grouped = {condition: [row for row in results if row["condition"] == condition] for condition in CONDITIONS}
    if any(len(rows) != 3 or any(not row["completion_rate_eligible"] for row in rows) for rows in grouped.values()):
        return "INCONCLUSIVE", "All nine preflight-passing live trajectories must start before classification."
    inventory_stable = all(row["score"]["discovery_qualified_run"] for row in grouped["deterministic-inventory"])
    boundary_stable = all(row["score"]["discovery_qualified_run"] for row in grouped["minimal-exploration-boundaries"])
    if inventory_stable:
        return "DETERMINISTIC_DISCOVERY_SUFFICIENT", "Deterministic inventory alone was reliable in all 3/3 runs."
    if boundary_stable:
        return "BOUNDARY_RULES_ADD_VALUE", "Inventory alone was not stable, while inventory plus Minimal Boundary rules was stable in all 3/3 runs."
    return "DISCOVERY_NOT_SUFFICIENT", "Neither deterministic-inventory arm was reliable in all 3/3 runs."


def main() -> int:
    parser = argparse.ArgumentParser(description="D12 deterministic evidence discovery probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d12-deterministic-evidence-discovery-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    target = base.fixture_root(FIXTURE)
    inventory = inventory_for(target)
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base.json_write(run_root / "evidence-inventory.json", {
        "probe": "D12-deterministic-evidence-discovery-probe", "fixture": FIXTURE,
        "generation": "generic path and filename role rules; no file contents interpreted", "entries": inventory,
    })
    # Reuse D11's tested preflight implementation with D12's conditions and prompts.
    harness.CONDITIONS = CONDITIONS
    harness.prompt_for = prompt_for
    preflight = harness.run_preflight(run_root, args)
    passed = all(row["status"] == "PASS" for row in preflight)
    if args.preflight_only or not passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": passed, "preflight": preflight}, ensure_ascii=False))
        return 0 if passed else 2
    results = [run_one(condition, repeat, run_root, args, inventory) for condition in CONDITIONS for repeat in range(1, 4)]
    decision, rationale = decision_for(results)
    report = {
        "probe": "D12-deterministic-evidence-discovery-probe", "fixture": FIXTURE, "model": MODEL,
        "contract": d04.DIAGNOSTIC_CONTRACT, "inventory": inventory, "preflight": preflight,
        "runs": results, "summary": {condition: summarize([row for row in results if row["condition"] == condition]) for condition in CONDITIONS},
        "decision": decision, "decision_rationale": rationale,
    }
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
