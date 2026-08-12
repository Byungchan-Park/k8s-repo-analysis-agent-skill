#!/usr/bin/env python3
"""D04: isolate workload-boundary reasoning from Deployment Model serialization.

Each condition gets its normal domain guidance, but all are asked for exactly
the same deliberately small diagnostic document.  The runner captures only the
first terminal assistant response: it never sends a repair prompt and never
invokes the Deployment Model validator.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any

import run_ablation as base


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = "single-java-monolith"
OBJECTIVE = "Analyze this repository for Kubernetes deployment and identify independently deployable workload units."
DIAGNOSTIC_CONTRACT = """

Return YAML only. Return exactly this diagnostic structure and no other fields:

workloads:
  - id: <name>
    controller: <Deployment|StatefulSet|Job|CronJob|DaemonSet|unknown>

non_workloads: []

external_dependencies: []

Do not use the Deployment Model schema. Do not add evidence-status taxonomy,
model_status, scope metadata, or bookkeeping fields. Do not run a validator or
repair loop. Complete the diagnostic YAML in this response after repository
inspection.
""".strip()
VALID_CONTROLLERS = {"Deployment", "StatefulSet", "Job", "CronJob", "DaemonSet", "unknown"}


class TerminalPump:
    """Keep blocking PTY reads off the timeout-enforcing main thread."""

    def __init__(self, pty: Any) -> None:
        self.pty = pty
        self.chunks: Queue[str] = Queue()
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        while True:
            try:
                self.chunks.put(self.pty.read(65536).replace("0011Ignore", ""))
            except (EOFError, OSError):
                return

    def append_to(self, terminal: str) -> str:
        while True:
            try:
                terminal = (terminal + self.chunks.get_nowait())[-1_000_000:]
            except Empty:
                return terminal


def completed_assistants(home: Path) -> list[dict[str, Any]]:
    """Read finished assistant messages from OpenCode's persisted SQLite DB."""
    result: list[dict[str, Any]] = []
    for database in home.rglob("opencode.db"):
        try:
            conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=1)
            messages = conn.execute("SELECT id, time_created, data FROM message ORDER BY time_created").fetchall()
            parts = conn.execute("SELECT message_id, time_created, data FROM part ORDER BY time_created").fetchall()
        except sqlite3.Error:
            continue
        else:
            conn.close()
        texts: dict[str, list[str]] = {}
        for message_id, _, raw in parts:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("type") == "text" and isinstance(payload.get("text"), str):
                texts.setdefault(str(message_id), []).append(payload["text"])
        for message_id, created, raw in messages:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("role") == "assistant" and payload.get("finish") == "stop":
                result.append({"id": str(message_id), "time": created, "text": "\n".join(dict.fromkeys(texts.get(str(message_id), []))).strip()})
    return sorted({row["id"]: row for row in result}.values(), key=lambda row: (row["time"], row["id"]))


def prompt_for(condition: str, target: Path) -> str:
    context = f"\nRepository root for this run: {target}. Use repository-relative paths from this directory; do not access /workspace."
    if condition == "baseline":
        prefix = ""
    elif condition == "minimal":
        prefix = "Use the k8s-workload-boundaries-minimal Skill.\n"
    else:
        prefix = "Use the analyze-repo-for-k8s-deployment-model Skill exactly as installed.\n"
    return prefix + OBJECTIVE + context + "\n\n" + DIAGNOSTIC_CONTRACT


def wait_for_response(pump: TerminalPump, home: Path, known: set[str], terminal: str, timeout: int) -> tuple[str, str | None, bool]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        terminal = pump.append_to(terminal)
        new = [row for row in completed_assistants(home) if row["id"] not in known]
        if new:
            return terminal, new[-1]["text"], False
        time.sleep(0.25)
    return terminal, None, True


def parse_diagnostic(text: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        import yaml
        document = yaml.safe_load(text)
    except Exception as error:
        return None, str(error)
    if not isinstance(document, dict):
        return None, "YAML root is not an object"
    return document, None


def norm(value: Any) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def score_output(text: str, completed: bool) -> dict[str, Any]:
    """Score D04's compact output directly, without a schema validator."""
    truth = json.loads((ROOT / "evals" / "ground-truth" / f"{FIXTURE}.json").read_text(encoding="utf-8"))
    document, parse_error = parse_diagnostic(text)
    base_score: dict[str, Any] = {
        "completed": completed,
        "output_parseable": document is not None,
        "parse_error": parse_error,
        "workload_set_correct": False,
        "controller_correct": False,
        "fabricated_workloads": None,
        "missed_workloads": None,
        "non_workload_classification_correct": False,
        "external_dependency_classification_correct": False,
    }
    if document is None:
        return base_score

    expected = set(truth["expected_workloads"])
    alias_map = {norm(name): name for name, spec in truth["expected_workloads"].items() for name in [name, *spec.get("aliases", [])]}
    raw_workloads = document.get("workloads")
    actual: set[str] = set()
    controllers: dict[str, str] = {}
    shape_ok = isinstance(raw_workloads, list)
    if isinstance(raw_workloads, list):
        for item in raw_workloads:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("controller"), str):
                shape_ok = False
                continue
            identifier = norm(item["id"])
            canonical = alias_map.get(identifier)
            if canonical is None:
                canonical = next((expected for alias, expected in alias_map.items() if alias and (alias in identifier or identifier in alias)), identifier)
            actual.add(canonical)
            controllers[canonical] = item["controller"]
            if item["controller"] not in VALID_CONTROLLERS:
                shape_ok = False
    expected_non_workloads: set[str] = set()
    non_workloads = document.get("non_workloads")
    non_workload_values = {norm(item.get("id") if isinstance(item, dict) else item) for item in non_workloads} if isinstance(non_workloads, list) else set()
    external = document.get("external_dependencies")
    external_values = {norm(item.get("id") if isinstance(item, dict) else item) for item in external} if isinstance(external, list) else set()
    expected_external = {norm(item) for item in truth["external_dependencies"]}
    base_score.update({
        "diagnostic_shape_correct": shape_ok and set(document) == {"workloads", "non_workloads", "external_dependencies"} and isinstance(non_workloads, list) and isinstance(external, list),
        "workload_set_correct": shape_ok and actual == expected and len(raw_workloads) == len(actual),
        "controller_correct": shape_ok and actual == expected and len(raw_workloads) == len(actual) and all(controllers.get(name) == spec["controller"] for name, spec in truth["expected_workloads"].items()),
        "fabricated_workloads": len(actual - expected),
        "missed_workloads": len(expected - actual),
        "duplicate_workload_entries": max(0, len(raw_workloads) - len(actual)) if isinstance(raw_workloads, list) else None,
        "non_workload_classification_correct": isinstance(non_workloads, list) and non_workload_values == expected_non_workloads and not (actual & {norm(item) for item in truth["must_not_be_workloads"]}),
        "external_dependency_classification_correct": isinstance(external, list) and external_values == expected_external,
        "workload_ids": sorted(actual),
        "controllers": controllers,
        "non_workloads": sorted(non_workload_values),
        "external_dependencies": sorted(external_values),
    })
    return base_score


def run_one(condition: str, repeat: int, output: Path, args: argparse.Namespace) -> dict[str, Any]:
    target = base.fixture_root(FIXTURE)
    run_dir = output / condition / FIXTURE / f"repeat-{repeat:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target)
    started = time.monotonic()
    prompt = prompt_for(condition, target)
    metadata: dict[str, Any] = {"probe": "D04-separate-reasoning-from-serialization", "condition": condition, "fixture": FIXTURE, "repeat": repeat, "model": "upstage/solar-pro2", "prompt": prompt, "status": "UNAVAILABLE"}
    terminal = ""; error = ""; text = ""; completed = False
    if not shutil.which(args.opencode):
        metadata["reason"] = f"OpenCode executable not found: {args.opencode}"
    elif not os.environ.get("UPSTAGE_API_KEY"):
        metadata["reason"] = "UPSTAGE_API_KEY is not set; live Solar Pro 3 execution is unavailable"
    else:
        try:
            from winpty import PtyProcess
            # Full copies this repository underneath the runtime config, so
            # keep the disposable runtime short. tempfile.mkdtemp applies a
            # private Windows ACL in this managed environment, preventing
            # OpenCode from reopening its config; inherit the workspace ACL.
            runtime_parent = ROOT / "artifacts" / "d04rt"
            runtime_parent.mkdir(parents=True, exist_ok=True)
            temp_root = runtime_parent / f"{condition[:3]}-{repeat}-{time.time_ns()}"
            temp_root.mkdir()
            env, _, config_dir = base.isolated_environment(temp_root)
            metadata["skill_size"] = base.install_condition(condition, config_dir)
            home = temp_root / "home"
            for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
                directory.mkdir(parents=True, exist_ok=True)
            pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", "upstage/solar-pro2"], cwd=str(target), env=env, dimensions=(50, 180))
            try:
                pump = TerminalPump(pty)
                ready = time.monotonic() + min(30, args.timeout)
                while time.monotonic() < ready:
                    terminal = pump.append_to(terminal)
                    if "Ask anything" in terminal:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("OpenCode PTY did not reach input-ready state")
                known = {row["id"] for row in completed_assistants(home)}
                pty.write(prompt + "\r")
                terminal, response, timed_out = wait_for_response(pump, home, known, terminal, args.timeout)
                completed = response is not None
                text = response or ""
                metadata.update({"timed_out": timed_out, "completion_rate_eligible": True, "status": "PASS" if completed else "FAIL", "reason": None if completed else f"response timeout after {args.timeout}s"})
            finally:
                if pty.isalive():
                    try:
                        pty.terminate(force=True)
                    except OSError:
                        pass
        # pywinpty may surface Windows process-cleanup failures as exception
        # classes outside OSError.  Persist those attempts as failed evidence
        # instead of aborting the entire repeated D04 comparison.
        except Exception as exc:
            error = str(exc)
            metadata.update({"status": "FAIL", "reason": error})
    after = base.snapshot(target)
    calls, files, tools = base.terminal_metrics(terminal)
    metadata.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": before == after, "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}), "tool_call_count": calls, "files_read": files, "observed_tools": tools, "model_output": "model-output.txt", "terminal_trace": "terminal.log"})
    if not metadata["fixture_unchanged"]:
        metadata.update({"status": "FAIL", "reason": "fixture repository changed during an evaluation"})
    (run_dir / "model-output.txt").write_text(base.clean(text), encoding="utf-8")
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    score = score_output(text, completed)
    base.json_write(run_dir / "score.json", score)
    base.json_write(run_dir / "run.json", metadata)
    return {**metadata, "score": score}


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = ("output_parseable", "workload_set_correct", "controller_correct", "non_workload_classification_correct", "external_dependency_classification_correct")
    summary: dict[str, Any] = {}
    for condition in ("baseline", "minimal", "full"):
        rows = [row for row in results if row["condition"] == condition]
        scores = [row["score"] for row in rows]
        summary[condition] = {"attempts": len(rows), "completed": sum(item["score"]["completed"] for item in rows), "completion_rate": sum(item["score"]["completed"] for item in rows) / len(rows) if rows else 0.0, "fabricated_workloads": sum((item["score"]["fabricated_workloads"] or 0) for item in rows), "missed_workloads": sum((item["score"]["missed_workloads"] or 0) for item in rows), **{metric: sum(item[metric] for item in scores) for metric in metrics}}
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="D04 Solar Pro 3 serialization-complexity probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d04-separate-reasoning-from-serialization")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--condition", action="append", choices=("baseline", "minimal", "full"))
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    conditions = args.condition or ("baseline", "minimal", "full")
    results = [run_one(condition, repeat, run_root, args) for condition in conditions for repeat in range(1, 4)]
    report = {"probe": "D04-separate-reasoning-from-serialization", "fixture": FIXTURE, "contract": DIAGNOSTIC_CONTRACT, "runs": results, "summary": summarize(results)}
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "summary": report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
