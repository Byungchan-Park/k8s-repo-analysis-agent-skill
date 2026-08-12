#!/usr/bin/env python3
"""D05: targeted Full-Skill output-contract ablation for Solar Pro 3.

This reuses D04's fixture, model, PTY runtime, timeout behavior, and compact
diagnostic contract.  Each variant starts from a fresh copy of the Full Skill
and removes exactly one named instruction block; the repository SKILL.md is
never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = d04.FIXTURE

# Each value is the exact Full-Skill source text removed in that variant.  The
# first variant is deliberately the canonical-output conflict observed in D04.
BLOCKS = {
    "output-template": (
        "### 6. Render output\n\n"
        "Read `assets/deployment-model-template.yaml` immediately before rendering. Follow its shape. The Deployment Model is an intermediate specification for a later manifest renderer; it is **not** Kubernetes manifest YAML.\n\n",
        "## Output\n\n"
        "Return the Deployment Model YAML only, unless the user explicitly asks for explanation. Use `assets/deployment-model-template.yaml` as the output template.\n",
    ),
    "validator-repair-loop": (
        "Run `python scripts/validate_deployment_model.py <output.yaml>` when script execution is available. If it fails, repair the model and rerun until it passes or the environment prevents execution.\n\n",
    ),
    "semantic-validation-checklist": (
        "Regardless of script availability, perform this semantic check:\n\n"
        "- every accepted production process belongs to exactly one workload unit;\n"
        "- every workload has a production start definition or explicitly records why it is unknown;\n"
        "- every multi-process split is supported by lifecycle evidence or marked unresolved;\n"
        "- observed/inferred decisions cite evidence;\n"
        "- unknowns state what evidence is missing;\n"
        "- workload type does not rely on a gotcha listed above;\n"
        "- relationships do not contradict workload boundaries;\n"
        "- no renderer convenience value was invented.\n\n",
    ),
    "evidence-status-bookkeeping": (
        "- Use only these evidence states: `observed`, `inferred`, `unknown`, `conflicted`, `not_applicable`.\n",
        "## Evidence policy\n\n"
        "Read `references/evidence-policy.md` if a material field is inferred, conflicted, or unknown. Keep evidence records short: repository-relative path, optional line range, and what the evidence proves.\n\n",
    ),
    "workflow-finalization": (
        "Track this checklist internally and do not skip a decision because a later field is easy to infer.\n\n"
        "- [ ] 1. Survey high-signal files.\n"
        "- [ ] 2. Enumerate production executable-process candidates.\n"
        "- [ ] 3. Accept/reject each candidate as a production process.\n"
        "- [ ] 4. Decide workload boundaries.\n"
        "- [ ] 5. Classify workload type for each accepted unit.\n"
        "- [ ] 6. Gather only fields required by the Deployment Model.\n"
        "- [ ] 7. Model workload relationships and external dependencies.\n"
        "- [ ] 8. Render the canonical Deployment Model.\n"
        "- [ ] 9. Validate and repair before returning.\n\n",
    ),
}


def remove_block(source: str, variant: str) -> tuple[str, list[str]]:
    removed: list[str] = []
    for block in BLOCKS[variant]:
        if source.count(block) != 1:
            raise RuntimeError(f"D05 block {variant!r} was not found exactly once in Full SKILL.md")
        source = source.replace(block, "", 1)
        removed.append(block)
    return source, removed


def install_variant(variant: str, config_dir: Path) -> dict[str, Any]:
    size = base.install_condition("full", config_dir)
    skill = config_dir / "skills" / "analyze-repo-for-k8s-deployment-model" / "SKILL.md"
    original = skill.read_text(encoding="utf-8")
    ablated, removed = remove_block(original, variant)
    skill.write_text(ablated, encoding="utf-8")
    return {
        "condition": "full",
        "variant": f"full-minus-{variant}",
        "original_skill_size": size,
        "ablated_skill_size": {"lines": len(ablated.splitlines()), "bytes": len(ablated.encode("utf-8"))},
        "removed_blocks": [
            {"text": text, "lines": len(text.splitlines()), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
            for text in removed
        ],
    }


def violation_metrics(text: str, score: dict[str, Any]) -> dict[str, bool]:
    document, _ = d04.parse_diagnostic(text)
    extra_fields = isinstance(document, dict) and set(document) != {"workloads", "non_workloads", "external_dependencies"}
    return {
        "prose_violation": not score["output_parseable"],
        "extra_field_violation": extra_fields,
        "diagnostic_shape_violation": not score.get("diagnostic_shape_correct", False),
    }


def run_one(variant: str, repeat: int, output: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = base.fixture_root(FIXTURE)
    condition = f"full-minus-{variant}"
    run_dir = output / condition / FIXTURE / f"repeat-{repeat:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target)
    started = time.monotonic()
    prompt = d04.prompt_for("full", target)
    metadata: dict[str, Any] = {
        "probe": "D05-targeted-full-skill-output-ablation", "condition": condition,
        "fixture": FIXTURE, "repeat": repeat, "model": "upstage/solar-pro2",
        "prompt": prompt, "timeout_seconds": args.timeout, "status": "UNAVAILABLE",
    }
    terminal = ""; error = ""; text = ""; completed = False
    if not shutil.which(args.opencode):
        metadata["reason"] = f"OpenCode executable not found: {args.opencode}"
    elif not os.environ.get("UPSTAGE_API_KEY"):
        metadata["reason"] = "UPSTAGE_API_KEY is not set; live Solar Pro 3 execution is unavailable"
    else:
        try:
            from winpty import PtyProcess
            # tempfile.mkdtemp applies a private Windows ACL in this managed
            # environment.  OpenCode then cannot reopen its config file.  A
            # short, uniquely named directory created with inherited ACLs
            # preserves D04's path-length protection without that failure.
            runtime_parent = ROOT / "artifacts" / "d05rt"
            runtime_parent.mkdir(parents=True, exist_ok=True)
            temp_root = runtime_parent / f"{variant[:3]}-{repeat}-{time.time_ns()}"
            temp_root.mkdir()
            env, _, config_dir = base.isolated_environment(temp_root)
            metadata["skill_ablation"] = install_variant(variant, config_dir)
            home = temp_root / "home"
            for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
                directory.mkdir(parents=True, exist_ok=True)
            pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", "upstage/solar-pro2"], cwd=str(target), env=env, dimensions=(50, 180))
            try:
                pump = d04.TerminalPump(pty)
                ready = time.monotonic() + min(30, args.timeout)
                while time.monotonic() < ready:
                    terminal = pump.append_to(terminal)
                    if "Ask anything" in terminal:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("OpenCode PTY did not reach input-ready state")
                known = {row["id"] for row in d04.completed_assistants(home)}
                pty.write(prompt + "\r")
                terminal, response, timed_out = d04.wait_for_response(pump, home, known, terminal, args.timeout)
                completed = response is not None
                text = response or ""
                metadata.update({"timed_out": timed_out, "completion_rate_eligible": True, "status": "PASS" if completed else "FAIL", "reason": None if completed else f"response timeout after {args.timeout}s"})
            finally:
                if pty.isalive():
                    try: pty.terminate(force=True)
                    except OSError: pass
        except (ImportError, OSError, RuntimeError, shutil.Error) as exc:
            error = str(exc)
            metadata.update({"status": "FAIL", "reason": error})
    after = base.snapshot(target)
    calls, files, tools = base.terminal_metrics(terminal)
    score = d04.score_output(text, completed)
    score.update(violation_metrics(text, score))
    metadata.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": before == after, "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}), "tool_call_count": calls, "files_read": files, "observed_tools": tools, "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    if not metadata["fixture_unchanged"]:
        metadata.update({"status": "FAIL", "reason": "fixture repository changed during an evaluation"})
    (run_dir / "model-output.txt").write_text(base.clean(text), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    base.json_write(run_dir / "score.json", score)
    base.json_write(run_dir / "run.json", metadata)
    return {**metadata, "score": score}


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = ("output_parseable", "workload_set_correct", "controller_correct", "prose_violation", "extra_field_violation", "diagnostic_shape_violation")
    rows = [row["score"] for row in results]
    return {"attempts": len(rows), "completed": sum(row["completed"] for row in rows), "completion_rate": sum(row["completed"] for row in rows) / len(rows), **{metric: sum(bool(row.get(metric)) for row in rows) for metric in metrics}}


def main() -> int:
    parser = argparse.ArgumentParser(description="D05 targeted Full-Skill ablation")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d05-targeted-full-skill-output-ablation")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--variant", action="append", choices=tuple(BLOCKS), default=[])
    args = parser.parse_args()
    variants = args.variant or ["output-template"]
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results = [run_one(variant, repeat, run_root, args) for variant in variants for repeat in range(1, 4)]
    report = {"probe": "D05-targeted-full-skill-output-ablation", "fixture": FIXTURE, "contract": d04.DIAGNOSTIC_CONTRACT, "variants_tested": variants, "runs": results, "summary": {variant: summarize([row for row in results if row["condition"] == f"full-minus-{variant}"]) for variant in variants}}
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "summary": report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
