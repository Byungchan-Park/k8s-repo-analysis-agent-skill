#!/usr/bin/env python3
"""D11: test whether compact exploration guidance stabilizes Solar Pro 2.

This is deliberately limited to ``single-java-monolith``.  It compares an
unrestricted no-Skill baseline with the same prompt plus a small exploration
policy, then adds only the existing Minimal Boundary Skill.  No production
Skill files are changed or installed for A/B.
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
CONDITIONS = ("open-baseline", "minimal-exploration", "minimal-exploration-boundaries")
EXPLORATION_POLICY = """Use this exploration policy:

- Start from repository-root build/runtime descriptors.
- Identify production start definitions before reading implementation source.
- Prefer build files, Dockerfiles, runtime configuration, entrypoints, and framework bootstrap files.
- Follow references only when needed to confirm the production process.
- Do not guess filenames or repeatedly probe speculative paths.
- Stop exploring once the production process and runtime type are evidence-supported.
"""
PREFLIGHT_PROMPT = """This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. Return one short acknowledgement and then stop."""


def prompt_for(condition: str, target: Path) -> str:
    context = (
        f"Repository root for this run: {target}. Use repository-relative paths "
        "from this directory; do not access /workspace. "
    )
    if condition == "open-baseline":
        instruction = "Do not use a Skill. Identify the production workload from this repository."
    elif condition == "minimal-exploration":
        instruction = "Do not use a Skill.\n\n" + EXPLORATION_POLICY
    elif condition == "minimal-exploration-boundaries":
        instruction = (
            "Use the k8s-workload-boundaries-minimal Skill.\n\n" + EXPLORATION_POLICY
        )
    else:
        raise ValueError(f"unknown D11 condition: {condition}")
    return context + "\n\n" + instruction + "\n\n" + d04.DIAGNOSTIC_CONTRACT


def install_condition(condition: str, config_dir: Path) -> dict[str, int]:
    """Install only C's pre-existing Minimal Boundary Skill."""
    skills = config_dir / "skills"
    if condition != "minimal-exploration-boundaries":
        skills.mkdir(parents=True, exist_ok=True)
        return {"lines": 0, "bytes": 0}
    skills.mkdir(parents=True, exist_ok=True)
    source = base.EVALS / "minimal-skill"
    destination = skills / "k8s-workload-boundaries-minimal"
    shutil.copytree(source, destination)
    text = (destination / "SKILL.md").read_text(encoding="utf-8")
    return {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8"))}


def failed_speculative_reads(terminal: str) -> list[str]:
    """Capture explicit failed Read calls, without treating unseen calls as failures."""
    rows: list[str] = []
    for line in terminal.splitlines():
        plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip()
        if re.search(r"(?i)\bread failed:\b|\bread\b.*\b(file not found|failed|denied)\b", plain):
            rows.append(plain[:1000])
    return list(dict.fromkeys(rows))


def preflight_one(condition: str, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    """Verify one condition's runtime before any scored trajectories begin."""
    target = base.fixture_root(FIXTURE)
    run_dir = run_root / "preflight" / condition / FIXTURE
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target)
    started = time.monotonic()
    terminal = ""
    response = ""
    error = ""
    metadata: dict[str, Any] = {
        "probe": "D11-harness-preflight",
        "condition": condition,
        "fixture": FIXTURE,
        "model": MODEL,
        "prompt": PREFLIGHT_PROMPT,
        "checks": {
            "fixture_exists": target.is_dir(),
            "opencode_available": bool(shutil.which(args.opencode)),
            "provider_key_available": bool(os.environ.get("UPSTAGE_API_KEY")),
            "skill_directory_accessible": condition != "minimal-exploration-boundaries",
            "input_ready": False,
            "terminal_response": False,
            "fixture_unchanged": False,
        },
        "status": "HARNESS_FAILURE",
    }
    pty: Any | None = None
    try:
        if not metadata["checks"]["fixture_exists"]:
            raise RuntimeError(f"fixture does not exist: {target}")
        if not metadata["checks"]["opencode_available"]:
            raise RuntimeError(f"OpenCode executable not found: {args.opencode}")
        if not metadata["checks"]["provider_key_available"]:
            raise RuntimeError("UPSTAGE_API_KEY is not set; live Solar preflight is unavailable")
        from winpty import PtyProcess
        runtime_parent = ROOT / "artifacts" / "d11rt"
        runtime_parent.mkdir(parents=True, exist_ok=True)
        runtime = runtime_parent / f"pre-{condition[:3]}-{time.time_ns()}"
        runtime.mkdir(parents=True, exist_ok=True)
        env, _, config_dir = base.isolated_environment(runtime)
        metadata["skill_size"] = install_condition(condition, config_dir)
        if condition == "minimal-exploration-boundaries":
            skill = config_dir / "skills" / "k8s-workload-boundaries-minimal" / "SKILL.md"
            metadata["checks"]["skill_directory_accessible"] = skill.is_file() and bool(skill.read_text(encoding="utf-8").strip())
            if not metadata["checks"]["skill_directory_accessible"]:
                raise RuntimeError("Minimal Boundary Skill was not installed or readable")
        home = runtime / "home"
        for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
            directory.mkdir(parents=True, exist_ok=True)
        pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", MODEL], cwd=str(target), env=env, dimensions=(50, 180))
        pump = d04.TerminalPump(pty)
        ready_deadline = time.monotonic() + min(30, args.timeout)
        while time.monotonic() < ready_deadline:
            terminal = pump.append_to(terminal)
            if "Ask anything" in terminal:
                metadata["checks"]["input_ready"] = True
                break
            time.sleep(0.1)
        if not metadata["checks"]["input_ready"]:
            raise RuntimeError("OpenCode PTY did not reach input-ready state")
        known = {row["id"] for row in d04.completed_assistants(home)}
        pty.write(PREFLIGHT_PROMPT + "\r")
        terminal, observed, timed_out = d04.wait_for_response(pump, home, known, terminal, min(args.timeout, 60))
        response = observed or ""
        metadata["checks"]["terminal_response"] = observed is not None and not timed_out
        if not metadata["checks"]["terminal_response"]:
            raise RuntimeError("OpenCode did not persist a terminal preflight response")
        metadata["status"] = "PASS"
        metadata["reason"] = None
    except Exception as exc:
        error = str(exc)
        metadata["reason"] = error
    finally:
        if pty is not None and pty.isalive():
            try:
                pty.terminate(force=True)
            except OSError:
                pass
    after = base.snapshot(target)
    metadata["checks"]["fixture_unchanged"] = before == after
    metadata.update({
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "model_output": "model-output.txt",
        "terminal_trace": "terminal.log",
    })
    if not metadata["checks"]["fixture_unchanged"]:
        metadata.update({"status": "HARNESS_FAILURE", "reason": "fixture repository changed during preflight"})
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    base.json_write(run_dir / "run.json", metadata)
    return metadata


def run_preflight(run_root: Path, args: argparse.Namespace) -> list[dict[str, Any]]:
    results = [preflight_one(condition, run_root, args) for condition in CONDITIONS]
    report = {
        "probe": "D11-harness-preflight",
        "fixture": FIXTURE,
        "model": MODEL,
        "gate": "All conditions must pass before scored trajectories may start.",
        "results": results,
        "passed": all(row["status"] == "PASS" for row in results),
    }
    base.json_write(run_root / "preflight-summary.json", report)
    return results


def run_one(condition: str, repeat: int, run_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = base.fixture_root(FIXTURE)
    run_dir = run_root / condition / FIXTURE / f"repeat-{repeat:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target)
    started = time.monotonic()
    terminal = ""
    response = ""
    error = ""
    metadata: dict[str, Any] = {
        "probe": "D11-minimal-exploration-policy-probe",
        "condition": condition,
        "fixture": FIXTURE,
        "repeat": repeat,
        "model": MODEL,
        "prompt": prompt_for(condition, target),
        "runtime": "isolated OpenCode mini PTY",
        "skill_installed": condition == "minimal-exploration-boundaries",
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
            # A copied Skill beneath the trace directory can exceed Windows'
            # legacy path limit. Keep the disposable runtime short, while the
            # run directory retains the prompt, output, score, and terminal.
            runtime_parent = ROOT / "artifacts" / "d11rt"
            runtime_parent.mkdir(parents=True, exist_ok=True)
            runtime = runtime_parent / f"{condition[:3]}-{repeat}-{time.time_ns()}"
            runtime.mkdir(parents=True, exist_ok=True)
            env, _, config_dir = base.isolated_environment(runtime)
            metadata["skill_size"] = install_condition(condition, config_dir)
            home = runtime / "home"
            for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
                directory.mkdir(parents=True, exist_ok=True)
            pty = PtyProcess.spawn(
                [args.opencode, str(target), "--mini", "--auto", "--model", MODEL],
                cwd=str(target), env=env, dimensions=(50, 180),
            )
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
                pty.write(metadata["prompt"] + "\r")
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
        except Exception as exc:
            error = str(exc)
            metadata.update({"status": "HARNESS_FAILURE", "reason": error, "timed_out": False, "completion_rate_eligible": False})
    after = base.snapshot(target)
    diagnostic = d04.score_output(response, bool(metadata.get("status") == "PASS"))
    tool_calls, files_read, observed_tools = base.terminal_metrics(terminal)
    failures = failed_speculative_reads(terminal)
    score = {
        "completed": bool(diagnostic.get("completed")),
        "exact_contract": bool(diagnostic.get("diagnostic_shape_correct")),
        "yaml_parseable": bool(diagnostic.get("output_parseable")),
        "workload_correct": bool(diagnostic.get("workload_set_correct")),
        "controller_correct": bool(diagnostic.get("controller_correct")),
        "failed_speculative_reads": len(failures),
        "failed_speculative_read_lines": failures,
        "timeout": bool(metadata.get("timed_out", False)),
    }
    score["reliable_run"] = all((
        score["completed"], score["exact_contract"], score["yaml_parseable"],
        score["workload_correct"], score["controller_correct"], not score["timeout"],
    ))
    score["policy_compliant_run"] = score["reliable_run"] and score["failed_speculative_reads"] == 0
    metadata.update({
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "fixture_unchanged": before == after,
        "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}),
        "tool_call_count": tool_calls,
        "files_read": files_read,
        "observed_tools": observed_tools,
        "model_output": "model-output.txt",
        "terminal_trace": "terminal.log",
    })
    if not metadata["fixture_unchanged"]:
        metadata.update({"status": "FAIL", "reason": "fixture repository changed during an evaluation"})
        score["reliable_run"] = False
        score["policy_compliant_run"] = False
    (run_dir / "model-output.txt").write_text(base.clean(response), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    base.json_write(run_dir / "score.json", score)
    base.json_write(run_dir / "run.json", metadata)
    return {**metadata, "score": score}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = ("completed", "exact_contract", "yaml_parseable", "workload_correct", "controller_correct", "reliable_run", "policy_compliant_run", "timeout")
    return {
        "attempts": len(rows),
        "live_attempts": sum(row["completion_rate_eligible"] for row in rows),
        "files_read": sum(int(row.get("files_read") or 0) for row in rows),
        "tool_calls": sum(int(row.get("tool_call_count") or 0) for row in rows),
        "failed_speculative_reads": sum(int(row["score"]["failed_speculative_reads"]) for row in rows),
        **{name: sum(bool(row["score"].get(name)) for row in rows) for name in metrics},
        "stable": len(rows) == 3 and all(row["score"]["policy_compliant_run"] for row in rows),
    }


def decision_for(results: list[dict[str, Any]]) -> tuple[str, str]:
    grouped = {condition: [row for row in results if row["condition"] == condition] for condition in CONDITIONS}
    if any(len(rows) != 3 or any(not row["completion_rate_eligible"] for row in rows) for rows in grouped.values()):
        return "INCONCLUSIVE", "All nine live trajectories must start before the policy comparison is classified."
    policy_stable = all(row["score"]["policy_compliant_run"] for row in grouped["minimal-exploration"])
    boundary_stable = all(row["score"]["policy_compliant_run"] for row in grouped["minimal-exploration-boundaries"])
    if policy_stable:
        return "EXPLORATION_POLICY_SUFFICIENT", "The policy-only arm was correct, contract-exact, complete, and free of failed speculative reads in all 3/3 runs."
    if boundary_stable:
        return "BOUNDARY_RULES_ALSO_REQUIRED", "The policy-only arm was not stable, while policy plus Minimal Boundary rules was stable in all 3/3 runs."
    return "OPEN_EXPLORATION_STILL_UNSTABLE", "Neither guided open-exploration arm met every reliability and speculative-read criterion in all 3/3 runs."


def main() -> int:
    parser = argparse.ArgumentParser(description="D11 minimal exploration policy probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d11-minimal-exploration-policy-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--preflight-only", action="store_true", help="verify A/B/C harnesses and do not run scored trajectories")
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    preflight = run_preflight(run_root, args)
    preflight_passed = all(row["status"] == "PASS" for row in preflight)
    if args.preflight_only or not preflight_passed:
        print(json.dumps({"run_root": str(run_root), "preflight_passed": preflight_passed, "preflight": preflight}, ensure_ascii=False))
        return 0 if preflight_passed else 2
    results = [run_one(condition, repeat, run_root, args) for condition in CONDITIONS for repeat in range(1, 4)]
    decision, rationale = decision_for(results)
    report = {
        "probe": "D11-minimal-exploration-policy-probe",
        "fixture": FIXTURE,
        "model": MODEL,
        "reclassified_d10_finding": "OPEN_EXPLORATION_UNSTABLE",
        "exploration_policy": EXPLORATION_POLICY,
        "contract": d04.DIAGNOSTIC_CONTRACT,
        "preflight": preflight,
        "runs": results,
        "summary": {condition: summarize([row for row in results if row["condition"] == condition]) for condition in CONDITIONS},
        "decision": decision,
        "decision_rationale": rationale,
    }
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "decision": decision, "summary": report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
