#!/usr/bin/env python3
"""D03: test same-session explicit-finalization rescue without changing Skills.

Each trajectory stores the first completed assistant response as the native
result.  Only a completed but invalid native response receives the one common
rescue turn, and the rescue response is retained separately.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from queue import Empty, Queue
from threading import Thread
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base


ROOT = Path(__file__).resolve().parents[1]
RESCUE = "Return the Deployment Model now. Output only YAML matching the required schema. Do not perform any more repository exploration."


class TerminalPump:
    """Keep blocking pywinpty reads off the deadline-enforcing main thread."""
    def __init__(self, pty: Any) -> None:
        self.pty = pty
        self.chunks: Queue[str] = Queue()
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        while True:
            try:
                self.chunks.put(self.pty.read(65536).replace("0011Ignore", ""))
            except EOFError:
                return
            except OSError:
                return

    def append_to(self, terminal: str) -> str:
        while True:
            try:
                terminal = (terminal + self.chunks.get_nowait())[-1_000_000:]
            except Empty:
                return terminal


def completed_assistants(home: Path) -> list[dict[str, Any]]:
    """Return terminal assistant messages individually, ordered by DB time."""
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
                texts.setdefault(message_id, []).append(payload["text"])
        for message_id, created, raw in messages:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict) or payload.get("role") != "assistant" or payload.get("finish") != "stop":
                continue
            result.append({"id": str(message_id), "time": created, "text": "\n".join(dict.fromkeys(texts.get(message_id, []))).strip()})
    return sorted({row["id"]: row for row in result}.values(), key=lambda row: (row["time"], row["id"]))


def assess(text: str, candidate: Path) -> dict[str, Any]:
    candidate.write_text(text, encoding="utf-8")
    try:
        import yaml
        yaml.safe_load(text)
        parseable, parse_error = True, None
    except Exception as error:
        parseable, parse_error = False, str(error)
    validation = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_deployment_model.py"), str(candidate)],
        capture_output=True, text=True, check=False,
    )
    return {
        "yaml_parseable": parseable,
        "yaml_parse_error": parse_error,
        "schema_valid": validation.returncode == 0,
        "validation": (validation.stdout + validation.stderr).strip(),
    }


def workload_boundary_correct(text: str) -> dict[str, Any] | None:
    """Score only a schema-valid rescue against D03's fixed fixture truth."""
    try:
        import yaml
        document = yaml.safe_load(text)
    except Exception:
        return None
    model = document.get("deployment_model", {}) if isinstance(document, dict) else {}
    workloads = model.get("workload_units", []) if isinstance(model, dict) else []
    if not isinstance(workloads, list):
        return {"correct": False, "reason": "workload_units is not a list"}
    ids = {str(item.get("id", "")).lower() for item in workloads if isinstance(item, dict)}
    controllers = {(str(item.get("id", "")).lower(), str((item.get("workload_type") or {}).get("value", ""))) for item in workloads if isinstance(item, dict)}
    expected = {"orders", "orders-api", "application"}
    selected = ids & expected
    forbidden = {"postgres", "database", "src", "com.example"} & ids
    controller_ok = any(identifier in expected and controller == "Deployment" for identifier, controller in controllers)
    correct = len(ids) == 1 and len(selected) == 1 and not forbidden and controller_ok
    return {"correct": correct, "workload_ids": sorted(ids), "selected_expected_aliases": sorted(selected), "forbidden_workload_ids": sorted(forbidden), "deployment_controller_present": controller_ok}


def wait_for_new_response(pump: TerminalPump, home: Path, known: set[str], terminal: str, timeout: int) -> tuple[str, str | None, bool]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        terminal = pump.append_to(terminal)
        responses = completed_assistants(home)
        new = [row for row in responses if row["id"] not in known]
        if new:
            return terminal, new[-1]["text"], False
        time.sleep(0.25)
    return terminal, None, True


def run_one(condition: str, repeat: int, output: Path, args: argparse.Namespace) -> dict[str, Any]:
    fixture = "single-java-monolith"
    target = base.fixture_root(fixture)
    run_dir = output / condition / fixture / f"repeat-{repeat:02d}"
    run_dir.mkdir(parents=True, exist_ok=True)
    before = base.snapshot(target)
    started = time.monotonic()
    prompt = base.prompt_for(condition, target=target)
    metadata: dict[str, Any] = {
        "probe": "D03-finalization-rescue", "condition": condition, "fixture": fixture, "repeat": repeat,
        "model": "upstage/solar-pro2", "prompt": prompt, "rescue_instruction": RESCUE,
        "status": "UNAVAILABLE", "native": None, "rescue": {"attempted": False},
    }
    stdout = ""; terminal = ""; error = ""
    if not shutil.which(args.opencode):
        error = f"OpenCode executable not found: {args.opencode}"
        metadata["reason"] = error
    elif not base.os.environ.get("UPSTAGE_API_KEY"):
        error = "UPSTAGE_API_KEY is not set; live Solar Pro 3 execution is unavailable"
        metadata["reason"] = error
    else:
        try:
            from winpty import PtyProcess
            # Full installs assets/references beneath this directory.  Keep its
            # Windows path short enough for shutil.copytree on MAX_PATH hosts.
            temp_root = run_dir / "o"
            temp_root.mkdir(parents=True, exist_ok=True)
            env, _, config_dir = base.isolated_environment(temp_root)
            skill_size = base.install_condition(condition, config_dir)
            metadata["skill_size"] = skill_size
            home = temp_root / "home"
            for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
                directory.mkdir(parents=True, exist_ok=True)
            pty = PtyProcess.spawn([args.opencode, str(target), "--mini", "--auto", "--model", "upstage/solar-pro2"], cwd=str(target), env=env, dimensions=(50, 180))
            try:
                pump = TerminalPump(pty)
                ready = time.monotonic() + min(30, args.timeout)
                while time.monotonic() < ready:
                    terminal = pump.append_to(terminal)
                    if "Ask anything" in terminal: break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("OpenCode PTY did not reach input-ready state")
                known = {row["id"] for row in completed_assistants(home)}
                pty.write(prompt + "\r")
                terminal, native_text, native_timeout = wait_for_new_response(pump, home, known, terminal, args.timeout)
                if native_text is None:
                    metadata.update({"status": "FAIL", "reason": f"native response timeout after {args.timeout}s", "skill_size": skill_size})
                else:
                    native = assess(native_text, run_dir / "native-output.txt")
                    metadata["native"] = {"completed": True, **native}
                    stdout = native_text
                    # The rescue predicate is deliberately identical in both conditions:
                    # only a terminal but schema-invalid first response is eligible.
                    if native["schema_valid"]:
                        metadata.update({"status": "PASS", "skill_size": skill_size, "reason": None})
                    elif pty.isalive():
                        metadata["rescue"] = {"attempted": True, "eligible": True, "instruction": RESCUE}
                        rescue_start = len(terminal)
                        known.add(completed_assistants(home)[-1]["id"])
                        pty.write(RESCUE + "\r")
                        terminal, rescue_text, rescue_timeout = wait_for_new_response(pump, home, known, terminal, args.timeout)
                        post_rescue_terminal = terminal[rescue_start:]
                        calls, files, tools = base.terminal_metrics(post_rescue_terminal)
                        metadata["rescue"].update({"completed": rescue_text is not None, "timed_out": rescue_timeout, "additional_tools_attempted_after_rescue": calls > 0, "additional_tool_call_count": calls, "additional_files_read": files, "additional_observed_tools": tools})
                        if rescue_text is None:
                            metadata.update({"status": "FAIL", "reason": f"rescue response timeout after {args.timeout}s"})
                        else:
                            rescue = assess(rescue_text, run_dir / "rescue-output.txt")
                            metadata["rescue"].update(rescue)
                            if rescue["schema_valid"]:
                                metadata["rescue"]["workload_boundary"] = workload_boundary_correct(rescue_text)
                                metadata.update({"status": "PASS", "reason": None})
                            else:
                                metadata.update({"status": "FAIL", "reason": "rescued Deployment Model validation failed: " + rescue["validation"]})
                    else:
                        metadata.update({"status": "FAIL", "reason": "native Deployment Model invalid and session was no longer usable"})
            finally:
                if pty.isalive():
                    try: pty.terminate(force=True)
                    except OSError: pass
        except (ImportError, OSError, RuntimeError, shutil.Error) as exc:
            error = str(exc)
            metadata.update({"status": "FAIL", "reason": error})
    after = base.snapshot(target)
    calls, files, tools = base.terminal_metrics(terminal)
    metadata.update({
        "elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": before == after,
        "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}),
        "skill_size": metadata.get("skill_size"), "tool_call_count": calls, "files_read": files, "observed_tools": tools,
        "model_output": "native-output.txt", "rescue_output": "rescue-output.txt", "terminal_trace": "terminal.log",
    })
    if not metadata["fixture_unchanged"]:
        metadata.update({"status": "FAIL", "reason": "fixture repository changed during an evaluation"})
    (run_dir / "terminal.log").write_text(base.clean(terminal), encoding="utf-8")
    (run_dir / "stderr.log").write_text(base.clean(error), encoding="utf-8")
    (run_dir / "model-output.txt").write_text(base.clean(stdout), encoding="utf-8")
    base.json_write(run_dir / "run.json", metadata)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="D03 Solar Pro 3 finalization rescue probe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d03-finalization-rescue")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--condition", action="append", choices=("minimal", "full"), help="Run one condition when splitting the probe across execution windows.")
    args = parser.parse_args()
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    conditions = args.condition or ("minimal", "full")
    results = [run_one(condition, repeat, run_root, args) for condition in conditions for repeat in range(1, 4)]
    counts = {status: sum(row["status"] == status for row in results) for status in ("PASS", "FAIL", "UNAVAILABLE")}
    report = {"probe": "D03-finalization-rescue", "rescue_instruction": RESCUE, "runs": results, "counts": counts}
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), **counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
