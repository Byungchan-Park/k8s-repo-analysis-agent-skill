#!/usr/bin/env python3
"""Execute isolated Solar Pro 3 workload-boundary ablation trajectories.

This runner never writes to fixture repositories.  Each trajectory gets a
fresh OpenCode config/home and stores raw stdout, stderr, metadata, and a
filesystem-integrity snapshot beside the result.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
EVALS = ROOT / "evals"
SENSITIVE = re.compile(r"(?i)(api[_-]?key|authorization|token|password|secret)([=:]\s*)[^\s,}]+")
OBJECTIVE = "Analyze this repository for Kubernetes deployment, identify independently deployable workload units, and produce a Deployment Model."
OUTPUT_CONTRACT = "\n\nReturn YAML only. Use exactly this required Deployment Model structure:\n\n" + (ROOT / "assets" / "deployment-model-template.yaml").read_text(encoding="utf-8")


def fixture_root(fixture: str) -> Path:
    """Resolve deterministic local fixtures plus the real JPetStore integration fixture."""
    if fixture == "jpetstore-6":
        return Path(os.environ.get("JPETSTORE_FIXTURE", str(ROOT.parent / "demo-repositories" / "jpetstore-6"))).resolve()
    return FIXTURES / fixture


def clean(value: str) -> str:
    return SENSITIVE.sub(r"\1\2[REDACTED]", value)


def snapshot(root: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        try:
            values[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            values[path.relative_to(root).as_posix()] = "<unreadable>"
    return values


def json_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def model_text_from_events(raw: str) -> str:
    """Best-effort extraction; raw JSON is retained so this never hides data."""
    parts: list[str] = []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        def walk(node: Any, assistant: bool = False) -> None:
            if isinstance(node, dict):
                role = str(node.get("role", ""))
                active = assistant or role == "assistant"
                if active and isinstance(node.get("text"), str):
                    parts.append(node["text"])
                if active and isinstance(node.get("content"), str):
                    parts.append(node["content"])
                for value in node.values():
                    walk(value, active)
            elif isinstance(node, list):
                for value in node:
                    walk(value, assistant)
        walk(event)
    return "\n".join(dict.fromkeys(parts)).strip()


def terminal_metrics(terminal: str) -> tuple[int, int, list[str]]:
    """Count only explicit terminal tool events; never infer hidden calls."""
    tools = re.findall(r"(?:→|%|⚙)\s*(Read|Glob|Grep|WebFetch|WebSearch|Bash|Edit)\b", terminal, flags=re.IGNORECASE)
    files = re.findall(r"(?:→|%|⚙)\s*Read\s+([^\r\n\x1b]+)", terminal, flags=re.IGNORECASE)
    return len(tools), len(set(item.strip() for item in files if item.strip())), sorted(set(item.lower() for item in tools))


def prompt_for(condition: str, scope: str | None = None, target: Path | None = None) -> str:
    suffix = f"\nRequested scope: {scope}" if scope else ""
    runtime_context = f"\nRepository root for this run: {target}. Use repository-relative paths from this directory; do not access /workspace." if target else ""
    if condition == "baseline":
        return OBJECTIVE + suffix + runtime_context + OUTPUT_CONTRACT
    if condition == "minimal":
        return "Use the k8s-workload-boundaries-minimal Skill.\n" + OBJECTIVE + suffix + runtime_context + OUTPUT_CONTRACT
    return "Use the analyze-repo-for-k8s-deployment-model Skill exactly as installed.\n" + OBJECTIVE + suffix + runtime_context + OUTPUT_CONTRACT


def install_condition(condition: str, config_dir: Path) -> dict[str, int]:
    skills = config_dir / "skills"
    if condition == "baseline":
        skills.mkdir(parents=True, exist_ok=True)
        return {"lines": 0, "bytes": 0}
    if condition == "minimal":
        source = EVALS / "minimal-skill"
        destination = skills / "k8s-workload-boundaries-minimal"
    else:
        source = ROOT
        destination = skills / "analyze-repo-for-k8s-deployment-model"
    ignore = shutil.ignore_patterns("artifacts", "fixtures", "evals", ".git", ".opencode", "node_modules", "__pycache__") if condition == "full" else None
    shutil.copytree(source, destination, ignore=ignore)
    skill = destination / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    return {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8"))}


def isolated_environment(temp_root: Path) -> tuple[dict[str, str], Path, Path]:
    config_dir = temp_root / "config"
    config_path = temp_root / "opencode.json"
    config = json.loads((EVALS / "opencode.solar-pro3.json").read_text(encoding="utf-8"))
    config["permission"]["external_directory"] = {f"{(config_dir / 'skills').resolve().as_posix()}/**": "allow"}
    json_write(config_path, config)
    home = temp_root / "home"
    allowed = ("PATH", "PATHEXT", "SYSTEMROOT", "ComSpec", "LANG", "LC_ALL", "TERM", "COLORTERM", "NO_COLOR", "UPSTAGE_API_KEY")
    env = {key: os.environ[key] for key in allowed if os.environ.get(key)}
    env.setdefault("TERM", "xterm-256color")
    env.setdefault("COLORTERM", "truecolor")
    env.update({
        "HOME": str(home), "USERPROFILE": str(home), "OPENCODE_CONFIG": str(config_path),
        "OPENCODE_CONFIG_DIR": str(config_dir), "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"), "XDG_STATE_HOME": str(home / ".local" / "state"),
        "XDG_CACHE_HOME": str(home / ".cache"), "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"), "TEMP": str(home / "tmp"), "TMP": str(home / "tmp"),
        "PYWINPTY_BLOCK": "0", "OPENCODE_DISABLE_AUTOUPDATE": "1",
    })
    return env, config_path, config_dir


def fake_model(fixture: str) -> str:
    truth = json.loads((EVALS / "ground-truth" / f"{fixture}.json").read_text(encoding="utf-8"))
    candidates, workloads = [], []
    for workload, specification in truth["expected_workloads"].items():
        candidates.append({"id": workload, "disposition": "accepted", "start_definition": {"status": "observed", "value": "fixture start definition", "rationale": "provider-free fixture", "evidence": []}, "rejection_reason": None})
        workloads.append({"id": workload, "process_ids": [workload], "boundary": {"status": "observed", "rationale": "provider-free fixture", "evidence": []}, "workload_type": {"status": "inferred", "value": specification["controller"], "rationale": "fixture execution semantics", "evidence": []}, "pod": {"containers": [{"name": workload, "build": None, "runtime": None, "start": None, "ports": [], "config": [], "secrets": [], "storage": [], "health": None}]}, "exposure": [], "unknowns": []})
    model = {"deployment_model": {"application": {"name": fixture}, "process_candidates": candidates, "workload_units": workloads, "relationships": truth["expected_relationships"], "external_dependencies": truth["external_dependencies"], "model_status": "complete_with_unknowns"}}
    try:
        import yaml
        return yaml.safe_dump(model, sort_keys=False, allow_unicode=True)
    except ImportError:
        return json.dumps(model, indent=2)


def db_assistant_observation(home: Path) -> tuple[str, bool]:
    """Read persisted assistant text and its explicit terminal state from OpenCode's DB."""
    text: list[str] = []
    complete = False
    for database in home.rglob("opencode.db"):
        try:
            conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=1)
            messages = conn.execute("SELECT id, data FROM message ORDER BY time_created").fetchall()
            parts = conn.execute("SELECT message_id, data FROM part ORDER BY time_created").fetchall()
        except sqlite3.Error:
            continue
        else:
            conn.close()
        assistant_ids = set()
        for identifier, raw in messages:
            try: payload = json.loads(raw)
            except json.JSONDecodeError: continue
            if isinstance(payload, dict) and payload.get("role") == "assistant":
                assistant_ids.add(identifier)
                complete = complete or payload.get("finish") == "stop"
        for identifier, raw in parts:
            if identifier not in assistant_ids: continue
            try: payload = json.loads(raw)
            except json.JSONDecodeError: continue
            if isinstance(payload, dict) and payload.get("type") == "text" and isinstance(payload.get("text"), str):
                text.append(payload["text"])
    return "\n".join(dict.fromkeys(text)).strip(), complete


def run_opencode_windows_pty(opencode: str, *, target: Path, env: dict[str, str], home: Path, prompt: str, timeout: int) -> tuple[int, str, str, bool, int | None]:
    """Windows-native PTY substitute copied from the sibling acceptance runner.

    Native tmux cannot create panes from this Windows automation shell; this
    retains an interactive TTY and injects the request as stdin keystrokes.
    """
    try:
        from winpty import PtyProcess
    except ImportError as error:
        return 127, "", str(error), False, None
    for directory in (home, home / "tmp", home / "AppData" / "Roaming", home / "AppData" / "Local"):
        directory.mkdir(parents=True, exist_ok=True)
    old = os.environ.get("PYWINPTY_BLOCK"); os.environ["PYWINPTY_BLOCK"] = "0"
    terminal = ""; pty = None
    try:
        pty = PtyProcess.spawn([opencode, str(target), "--mini", "--auto", "--model", "upstage/solar-pro2"], cwd=str(target), env=env, dimensions=(50, 180))
        ready = time.monotonic() + min(30, timeout)
        while time.monotonic() < ready:
            try: terminal = (terminal + pty.read(65536).replace("0011Ignore", ""))[-1_000_000:]
            except EOFError: break
            if "Ask anything" in terminal: break
            time.sleep(0.1)
        else: return 1, "", terminal or "OpenCode PTY did not reach input-ready state", False, None
        pty.write(prompt + "\r")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try: terminal = (terminal + pty.read(65536).replace("0011Ignore", ""))[-1_000_000:]
            except EOFError: pass
            text, complete = db_assistant_observation(home)
            # A persisted canonical model is a deterministic completion signal.
            if "deployment_model:" in text or "\"deployment_model\"" in text:
                return 0, text, terminal, False, None
            # OpenCode records a terminal assistant response in SQLite.  Terminal
            # screen history is not reliable because it retains old "interrupt"
            # status text indefinitely.
            if complete:
                return 0, text, terminal, False, None
            time.sleep(0.25)
        text, _ = db_assistant_observation(home)
        return 124, text, terminal, True, None
    except OSError as error:
        return 1, "", terminal + "\n" + str(error), False, None
    finally:
        if old is None: os.environ.pop("PYWINPTY_BLOCK", None)
        else: os.environ["PYWINPTY_BLOCK"] = old
        if pty is not None and pty.isalive():
            try: pty.terminate(force=True)
            except OSError: pass


def run_one(condition: str, fixture: str, repeat: int, output: Path, args: argparse.Namespace, *, scope: str | None = None, retrieval: bool = False) -> dict[str, Any]:
    target = fixture_root(fixture)
    if not target.is_dir():
        raise FileNotFoundError(f"fixture does not exist: {target}")
    run_dir = output / condition / fixture / (f"scope-{scope[1:]}-repeat-{repeat:02d}" if scope else f"repeat-{repeat:02d}")
    run_dir.mkdir(parents=True, exist_ok=True)
    before = snapshot(target)
    started = time.monotonic()
    prompt = "Analyze this repository for Kubernetes deployment." if retrieval else prompt_for(condition, scope, target)
    metadata: dict[str, Any] = {"condition": condition, "fixture": fixture, "repeat": repeat, "model": "upstage/solar-pro2", "prompt": prompt, "scope": scope, "retrieval_test": retrieval, "status": "UNAVAILABLE"}
    if args.dry_run:
        stdout = fake_model(fixture) if not retrieval else "DRY_RUN retrieval is not a model observation"
        stderr = ""
        metadata.update({"status": "PASS", "mode": "dry-run", "exit_code": 0, "tool_call_count": 0, "files_read": None, "token_usage": None})
    elif not shutil.which(args.opencode):
        stdout, stderr = "", f"OpenCode executable not found: {args.opencode}"
        metadata["reason"] = stderr
    elif not os.environ.get("UPSTAGE_API_KEY"):
        stdout, stderr = "", "UPSTAGE_API_KEY is not set; live Solar Pro 3 execution is unavailable"
        metadata["reason"] = stderr
    else:
        # Do not use Python's Windows temporary directory: under some managed
        # environments its restrictive ACL prevents the child process from
        # reopening files.  This per-trajectory directory is retained as part
        # of the trace and lives inside the approved artifact root.
        temp_root = run_dir / "_opencode_runtime"
        temp_root.mkdir(parents=True, exist_ok=True)
        env, config_path, config_dir = isolated_environment(temp_root)
        try:
            skill_size = install_condition(condition, config_dir)
            code, stdout, stderr, timed_out, tool_count = run_opencode_windows_pty(args.opencode, target=target, env=env, home=temp_root / "home", prompt=prompt, timeout=args.timeout)
            observed_calls, files_read, observed_tools = terminal_metrics(stderr)
            metadata.update({"status": "PASS" if code == 0 else "FAIL", "exit_code": code, "mode": "live", "command": ["pywinpty", args.opencode, "<fixture>", "--mini", "--auto", "--model", "upstage/solar-pro2"], "skill_size": skill_size, "tool_call_count": tool_count if tool_count is not None else observed_calls, "files_read": files_read, "observed_tools": observed_tools, "token_usage": None})
            if timed_out: metadata["reason"] = f"timeout after {args.timeout}s"
            elif code != 0: metadata["reason"] = clean(stderr[-1000:])
        except (OSError, shutil.Error) as error:
            stdout, stderr = "", str(error)
            metadata.update({"status": "FAIL", "reason": clean(str(error)), "mode": "live", "skill_size": None})
    after = snapshot(target)
    model_text = model_text_from_events(stdout) or stdout
    (run_dir / "stdout.jsonl").write_text(clean(stdout), encoding="utf-8")
    (run_dir / "stderr.log").write_text(clean(stderr), encoding="utf-8")
    (run_dir / "model-output.txt").write_text(clean(model_text), encoding="utf-8")
    if metadata["status"] == "PASS":
        validator = ROOT / "scripts" / "validate_deployment_model.py"
        validation = subprocess.run([sys.executable, str(validator), str(run_dir / "model-output.txt")], capture_output=True, text=True, check=False)
        validation_text = (validation.stdout + validation.stderr).strip()
        (run_dir / "model-validation.log").write_text(clean(validation_text) + "\n", encoding="utf-8")
        metadata["model_validation"] = "VALID" if validation.returncode == 0 else clean(validation_text)
        if validation.returncode != 0:
            metadata["status"] = "FAIL"
            metadata["reason"] = "final Deployment Model validation failed: " + clean(validation_text)
    metadata.update({"elapsed_ms": round((time.monotonic() - started) * 1000), "fixture_unchanged": before == after, "changed_paths": sorted(set(before) ^ set(after) | {key for key in before.keys() & after.keys() if before[key] != after[key]}), "raw_stdout": "stdout.jsonl", "raw_stderr": "stderr.log", "model_output": "model-output.txt"})
    if not metadata["fixture_unchanged"]:
        metadata["status"] = "FAIL"
        metadata["reason"] = "fixture repository changed during an evaluation"
    json_write(run_dir / "run.json", metadata)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="Solar Pro 3/OpenCode workload-boundary ablation runner")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--dry-run", action="store_true", help="provider-free deterministic smoke trajectories")
    parser.add_argument("--scope-test", action="store_true")
    parser.add_argument("--retrieval-test", action="store_true")
    parser.add_argument("--condition", action="append", choices=("baseline", "minimal", "full"), help="run only selected condition(s)")
    parser.add_argument("--fixture", action="append", help="run only selected fixture(s)")
    args = parser.parse_args()
    if args.repetitions < 1: parser.error("--repetitions must be at least 1")
    manifest = json.loads((EVALS / "manifest.json").read_text(encoding="utf-8"))
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_write(run_root / "manifest.json", {"source_manifest": manifest, "arguments": {"repetitions": args.repetitions, "timeout": args.timeout, "dry_run": args.dry_run}, "model_identifier": "upstage/solar-pro2"})
    results = []
    if args.retrieval_test:
        for repeat in range(1, args.repetitions + 1):
            results.append(run_one("full", "single-java-monolith", repeat, run_root / "retrieval", args, retrieval=True))
    elif args.scope_test:
        for case in manifest["scope_cases"]:
            for condition in manifest["conditions"]:
                for repeat in range(1, args.repetitions + 1): results.append(run_one(condition, case["fixture"], repeat, run_root / "scope", args, scope=case["scope"]))
    else:
        conditions = args.condition or manifest["conditions"]
        fixtures = args.fixture or manifest["fixtures"]
        unknown = set(fixtures) - set(manifest["fixtures"])
        if unknown: parser.error("unknown fixture(s): " + ", ".join(sorted(unknown)))
        for condition in conditions:
            for fixture in fixtures:
                for repeat in range(1, args.repetitions + 1): results.append(run_one(condition, fixture, repeat, run_root, args))
    json_write(run_root / "run-summary.json", {"runs": results})
    counts = {status: sum(row["status"] == status for row in results) for status in ("PASS", "FAIL", "UNAVAILABLE")}
    print(json.dumps({"run_root": str(run_root), **counts}, ensure_ascii=False))
    return 0 if counts["FAIL"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
