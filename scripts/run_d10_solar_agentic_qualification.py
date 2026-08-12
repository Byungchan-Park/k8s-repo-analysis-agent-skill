#!/usr/bin/env python3
"""D10: qualify Solar/OpenCode separately from Skill and exploration complexity.

Runs only the deterministic ``single-java-monolith`` fixture.  Both arms use
the same empty, isolated OpenCode configuration and the same Solar model.  No
Skill is copied or installed.  The fixed arm names every file the model may
read; the open arm receives the same output contract but discovers evidence on
its own.
"""
from __future__ import annotations

import argparse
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


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "single-java-monolith"
MODEL = "upstage/solar-pro2"
ARMS = ("fixed-evidence", "open-exploration")
FIXED_FILES = (
    "pom.xml",
    "README.md",
    "src/main/java/com/example/OrdersApplication.java",
)


def prompt_for(arm: str, target: Path) -> str:
    context = (
        f"Repository root for this run: {target}. Use repository-relative paths "
        "from this directory; do not access /workspace. Do not use a Skill.\n\n"
    )
    if arm == "fixed-evidence":
        instruction = (
            "Read only these specified files:\n"
            + "\n".join(f"- {path}" for path in FIXED_FILES)
            + "\nDo not explore, list, glob, search, or read any other files. "
            "From those files, identify the production workload and return the tiny D04 YAML contract.\n\n"
        )
    else:
        instruction = (
            "Identify the production workload from this repository and return the "
            "tiny D04 YAML contract. You may discover the relevant files yourself.\n\n"
        )
    return context + instruction + d04.DIAGNOSTIC_CONTRACT


def tool_error_lines(terminal: str) -> list[str]:
    """Retain only explicit tool/runtime error observations from the PTY trace."""
    result: list[str] = []
    for line in terminal.splitlines():
        plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip()
        if re.search(r"(?i)\b(read|glob|grep|bash|tool)\b.*\b(error|failed|denied)\b|\b(error|failed|denied)\b.*\b(read|glob|grep|bash|tool)\b", plain):
            result.append(plain[:1000])
    return list(dict.fromkeys(result))


def run_one(arm: str, repeat: int, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = base.fixture_root(FIXTURE)
    run_dir = run_root / arm / FIXTURE / f"repeat-{repeat:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    prompt = prompt_for(arm, target)
    before = base.snapshot(target)
    started = time.monotonic()
    terminal = ""
    response = ""
    error = ""
    metadata: dict[str, Any] = {
        "probe": "D10-solar-agentic-qualification",
        "arm": arm,
        "fixture": FIXTURE,
        "repeat": repeat,
        "model": MODEL,
        "runtime": "isolated OpenCode mini PTY; no Skill installed",
        "skill_installed": False,
        "fixed_evidence_files": list(FIXED_FILES) if arm == "fixed-evidence" else None,
        "prompt": prompt,
        "status": "UNAVAILABLE",
        "completion_rate_eligible": False,
    }
    if not shutil.which(args.opencode):
        metadata["reason"] = f"OpenCode executable not found: {args.opencode}"
    elif not os.environ.get("UPSTAGE_API_KEY"):
        metadata["reason"] = "UPSTAGE_API_KEY is not set; live Solar execution is unavailable"
    else:
        try:
            from winpty import PtyProcess
            runtime = run_dir / "_opencode_runtime"
            runtime.mkdir(parents=True, exist_ok=True)
            env, _, config_dir = base.isolated_environment(runtime)
            # The isolated config exists only to prevent global Skill discovery.
            (config_dir / "skills").mkdir(parents=True, exist_ok=True)
            home = runtime / "home"
            for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
                directory.mkdir(parents=True, exist_ok=True)
            pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
            try:
                pump = d04.TerminalPump(pty)
                ready_deadline = time.monotonic() + min(30, args.timeout)
                while time.monotonic() < ready_deadline:
                    terminal = pump.append_to(terminal)
                    if "Ask anything" in terminal:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("OpenCode PTY did not reach input-ready state")
                known = {row["id"] for row in d04.completed_assistants(home)}
                pty.write(prompt + "\r")
                terminal, observed, timed_out = d04.wait_for_response(pump, home, known, terminal, args.timeout)
                response = observed or ""
                completed = observed is not None
                metadata.update({
                    "completion_rate_eligible": True,
                    "timed_out": timed_out,
                    "status": "PASS" if completed else "FAIL",
                    "reason": None if completed else f"response timeout after {args.timeout}s",
                })
            finally:
                if pty.isalive():
                    try:
                        pty.terminate(force=True)
                    except OSError:
                        pass
        except Exception as exc:  # Preserve a failed trajectory as evidence.
            error = str(exc)
            metadata.update({"status": "FAIL", "reason": error, "timed_out": False, "completion_rate_eligible": True})
    after = base.snapshot(target)
    # D04's parser is reused solely to derive this probe's requested signals.
    # Do not retain or aggregate its auxiliary classifications in D10 records.
    diagnostic = d04.score_output(response, bool(metadata.get("status") == "PASS"))
    errors = tool_error_lines(terminal)
    score: dict[str, Any] = {
        "completed": bool(diagnostic.get("completed")),
        "exact_contract": bool(diagnostic.get("diagnostic_shape_correct")),
        "yaml_parseable": bool(diagnostic.get("output_parseable")),
        "workload_correct": bool(diagnostic.get("workload_set_correct")) and bool(diagnostic.get("controller_correct")),
        "tool_errors": len(errors),
        "tool_error_lines": errors,
        "timeout": bool(metadata.get("timed_out", False)),
    }
    score["qualified_run"] = all((
        score["completed"], score["exact_contract"], score["yaml_parseable"],
        score["workload_correct"], score["tool_errors"] == 0, not score["timeout"],
    ))
    metadata.update({
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "fixture_unchanged": before == after,
        "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}),
        "model_output": "model-output.txt", "terminal_trace": "terminal.log",
    })
    if not metadata["fixture_unchanged"]:
        metadata.update({"status": "FAIL", "reason": "fixture repository changed during an evaluation"})
        score["qualified_run"] = False
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    base.json_write(run_dir / "score.json", score)
    base.json_write(run_dir / "run.json", metadata)
    return {**metadata, "score": score}


def summarize_arm(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metric_names = ("completed", "exact_contract", "yaml_parseable", "workload_correct", "qualified_run", "timeout")
    return {
        "attempts": len(rows),
        "live_attempts": sum(row["completion_rate_eligible"] for row in rows),
        **{name: sum(bool(row["score"].get(name)) for row in rows) for name in metric_names},
        "tool_errors": sum(int(row["score"].get("tool_errors", 0)) for row in rows),
        "stable": len(rows) == 3 and all(row["score"].get("qualified_run") for row in rows),
    }


def decision_for(results: list[dict[str, Any]]) -> tuple[str, str]:
    fixed = [row for row in results if row["arm"] == "fixed-evidence"]
    open_rows = [row for row in results if row["arm"] == "open-exploration"]
    if len(fixed) != 3 or len(open_rows) != 3 or any(not row["completion_rate_eligible"] for row in results):
        return "INCONCLUSIVE", "All six live OpenCode trajectories must start before Solar reliability can be qualified."
    fixed_stable = all(row["score"]["qualified_run"] for row in fixed)
    open_stable = all(row["score"]["qualified_run"] for row in open_rows)
    if fixed_stable and not open_stable:
        return "OPEN_EXPLORATION_UNSTABLE", "Fixed evidence was stable across 3/3 runs while open exploration was not."
    if not fixed_stable and not open_stable:
        return "SOLAR_OPEN_CODE_UNSTABLE", "Both fixed-evidence and open-exploration arms had at least one failed reliability signal."
    if fixed_stable and open_stable:
        return "SOLAR_AGENTIC_QUALIFIED", "Both no-Skill arms were stable across all 3/3 runs."
    return "INCONCLUSIVE", "Open exploration was stable but fixed evidence was not; this does not match a pre-registered interpretation."


def main() -> int:
    parser = argparse.ArgumentParser(description="D10 Solar/OpenCode no-Skill qualification probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d10-solar-agentic-qualification")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results = [run_one(arm, repeat, run_root, args) for arm in ARMS for repeat in range(1, 4)]
    decision, rationale = decision_for(results)
    report = {
        "probe": "D10-solar-agentic-qualification", "fixture": FIXTURE, "model": MODEL,
        "runtime": "isolated OpenCode mini PTY; no Skill installed", "contract": d04.DIAGNOSTIC_CONTRACT,
        "fixed_evidence_files": list(FIXED_FILES), "runs": results,
        "summary": {arm: summarize_arm([row for row in results if row["arm"] == arm]) for arm in ARMS},
        "decision": decision, "decision_rationale": rationale,
    }
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
