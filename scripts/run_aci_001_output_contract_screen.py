#!/usr/bin/env python3
"""ACI-001 preflight-gated structured-vs-free-form output screen."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.aci_001_output_contract import (
    normalize_freeform_yaml,
    render_structured_intermediate,
    score_final_payload,
    structured_output_format,
    validate_canonical_yaml,
)


CONDITIONS = ("structured_intermediate", "freeform_normalized")
REPEATS = 2
FIXTURE = "api-worker"
MODEL = {"providerID": "upstage", "modelID": "solar-pro2"}
RUNTIME_ROOT = ROOT / "artifacts" / "a01rt"
PROMPT = (
    "Analyze this repository for Kubernetes deployment, identify independently "
    "deployable workload units, and produce a Deployment Model. Return only the "
    "requested Deployment Model without commentary. Use exactly this canonical "
    "structure:\n\n"
    + (ROOT / "assets" / "deployment-model-template.yaml").read_text(encoding="utf-8")
)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def snapshot(root: Path) -> dict[str, str]:
    if root.is_file():
        return {root.name: hashlib.sha256(root.read_bytes()).hexdigest()}
    return {
        item.relative_to(root).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
        for item in sorted(root.rglob("*"))
        if item.is_file()
    }


def freeze_input(run_root: Path) -> dict[str, object]:
    """Freeze the fixture and truth, returning source and frozen SHA-256 maps."""
    source_fixture = ROOT / "fixtures" / FIXTURE
    source_truth = ROOT / "evals" / "ground-truth" / f"{FIXTURE}.json"
    if not source_fixture.is_dir() or not source_truth.is_file():
        raise FileNotFoundError("api-worker fixture or ground truth is missing")
    frozen_root = run_root / "frozen-input"
    frozen_fixture = frozen_root / "fixture"
    frozen_truth = frozen_root / "ground-truth" / source_truth.name
    shutil.copytree(source_fixture, frozen_fixture)
    frozen_truth.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_truth, frozen_truth)
    record: dict[str, object] = {
        "fixture": FIXTURE,
        "source_fixture": str(source_fixture),
        "source_truth": str(source_truth),
        "source_fixture_sha256": snapshot(source_fixture),
        "source_truth_sha256": snapshot(source_truth),
        "frozen_fixture_sha256": snapshot(frozen_fixture),
        "frozen_truth_sha256": snapshot(frozen_truth),
    }
    write_json(frozen_root / "snapshot.json", record)
    return record


def _fixture_integrity(frozen: Path) -> tuple[bool, dict[str, object]]:
    record_path = frozen.parent / "snapshot.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    source_fixture = Path(record["source_fixture"])
    source_truth = Path(record["source_truth"])
    current = {
        "source_fixture_sha256": snapshot(source_fixture),
        "source_truth_sha256": snapshot(source_truth),
        "frozen_fixture_sha256": snapshot(frozen),
        "frozen_truth_sha256": snapshot(frozen.parent / "ground-truth" / f"{FIXTURE}.json"),
    }
    expected = {key: record[key] for key in current}
    return current == expected, current


def finalize_freeform(raw: str, output: Path) -> dict[str, object]:
    """Persist raw free-form output before applying the deterministic boundary."""
    output.mkdir(parents=True, exist_ok=True)
    (output / "raw-output.txt").write_text(raw, encoding="utf-8")
    payload, rule, error = normalize_freeform_yaml(raw)
    result: dict[str, object] = {
        "normalization_rule": rule,
        "normalization_error": error,
        "final_payload_available": payload is not None,
    }
    if payload is not None:
        (output / "final-output.yaml").write_text(payload, encoding="utf-8")
    return result


def finalize_structured(raw: object, output: Path) -> dict[str, object]:
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "raw-structured-output.json", raw)
    if not isinstance(raw, dict):
        return {"normalization_rule": "STRUCTURED_REJECTED", "normalization_error": "structured output is not an object", "final_payload_available": False}
    payload = render_structured_intermediate(raw)
    (output / "final-output.yaml").write_text(payload, encoding="utf-8")
    return {"normalization_rule": "STRUCTURED_JSON_TO_YAML", "normalization_error": None, "final_payload_available": True}


def summarize(results: list[dict[str, object]], preflights: list[dict[str, object]]) -> dict[str, object]:
    failed_preflight = any(item.get("status") != "PASS" for item in preflights)
    report: dict[str, object] = {
        "classification": "HARNESS_FAILURE" if failed_preflight else "COMPLETE",
        "preflights": preflights,
        "scored_primary_trajectories": 0 if failed_preflight else len(results),
        "provider_call_cap": None,
    }
    if failed_preflight:
        report["results"] = []
        report["model_denominators"] = None
        return report
    report["results"] = results
    report["model_denominators"] = {
        condition: sum(item.get("condition") == condition for item in results)
        for condition in CONDITIONS
    }
    if any(item.get("status") == "HARNESS_FAILURE" for item in results):
        report["classification"] = "HARNESS_FAILURE"
    elif any(item.get("status") != "PASS" for item in results):
        report["classification"] = "MODEL_FAILURE"
    return report


def _runtime(label: str) -> Path:
    path = RUNTIME_ROOT / f"{label}-{time.time_ns()}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def _isolated_environment(runtime: Path) -> dict[str, str]:
    home = runtime / "home"
    config = runtime / "config"
    temporary = home / "tmp"
    for path in (home, config, temporary, home / "AppData" / "Roaming", home / "AppData" / "Local"):
        path.mkdir(parents=True, exist_ok=True)
    config_path = runtime / "opencode.json"
    shutil.copy2(ROOT / "evals" / "opencode.solar-pro3.json", config_path)
    environment = os.environ.copy()
    environment.update({
        "HOME": str(home),
        "USERPROFILE": str(home),
        "OPENCODE_CONFIG_DIR": str(config),
        "OPENCODE_CONFIG": str(config_path),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "TEMP": str(temporary),
        "TMP": str(temporary),
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
    })
    return environment


def _available_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _request(base_url: str, method: str, path: str, body: object | None, timeout: float) -> object:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        base_url + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code} {method} {path}: {detail}") from error


def _start_server(frozen: Path, directory: Path, runtime: Path, args: argparse.Namespace) -> tuple[subprocess.Popen[str], str]:
    port = _available_port()
    base_url = f"http://127.0.0.1:{port}"
    stdout_path = directory / "server-stdout.log"
    stderr_path = directory / "server-stderr.log"
    stdout = stdout_path.open("w", encoding="utf-8")
    stderr = stderr_path.open("w", encoding="utf-8")
    try:
        process = subprocess.Popen(
            [args.opencode, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
            cwd=frozen,
            env=_isolated_environment(runtime),
            stdout=stdout,
            stderr=stderr,
            text=True,
        )
    except Exception:
        stdout.close()
        stderr.close()
        raise
    process._aci_log_files = (stdout, stderr)  # type: ignore[attr-defined]
    try:
        deadline = time.monotonic() + min(float(args.timeout), 60.0)
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"OpenCode server exited before health readiness with code {process.returncode}")
            try:
                health = _request(base_url, "GET", "/global/health", None, 1.0)
                if isinstance(health, dict) and health.get("healthy") is True:
                    return process, base_url
            except (OSError, RuntimeError):
                pass
            time.sleep(0.1)
        raise RuntimeError("OpenCode server did not reach /global/health readiness")
    except Exception:
        _stop_server(process)
        raise


def _stop_server(process: subprocess.Popen[str] | None) -> None:
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    for handle in getattr(process, "_aci_log_files", ()):
        handle.close()


def _session_prompt(base_url: str, condition: str, prompt: str, timeout: float) -> tuple[dict[str, object], object]:
    session = _request(base_url, "POST", "/session", {}, timeout)
    if not isinstance(session, dict) or not isinstance(session.get("id"), str):
        raise RuntimeError(f"session API returned no session id: {session!r}")
    request: dict[str, object] = {
        "model": MODEL,
        "parts": [{"type": "text", "text": prompt}],
    }
    if condition == "structured_intermediate":
        request["outputFormat"] = structured_output_format()
    response = _request(
        base_url,
        "POST",
        f"/session/{urllib.parse.quote(session['id'], safe='')}/message",
        request,
        timeout,
    )
    if not isinstance(response, dict) or not isinstance(response.get("info"), dict):
        raise RuntimeError(f"session.prompt returned no terminal message info: {response!r}")
    return request, response


def _freeform_text(response: dict[str, object]) -> str:
    parts = response.get("parts")
    if not isinstance(parts, list):
        return ""
    return "\n".join(
        str(part["text"])
        for part in parts
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
    )


def preflight(
    condition: Literal["structured_intermediate", "freeform_normalized"],
    frozen: Path,
    args: argparse.Namespace,
) -> dict[str, object]:
    directory = args.run_root / "preflight" / condition
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "server-stdout.log").touch()
    (directory / "server-stderr.log").touch()
    runtime = _runtime(f"pre-{condition[:3]}")
    process: subprocess.Popen[str] | None = None
    intact, hashes = _fixture_integrity(frozen)
    checks: dict[str, object] = {
        "fixture_integrity": intact,
        "opencode_available": bool(shutil.which(args.opencode)),
        "provider_credential_available": bool(os.environ.get("UPSTAGE_API_KEY")),
        "input_ready": False,
        "terminal_response": False,
        "structured_output": condition != "structured_intermediate",
    }
    result: dict[str, object] = {"condition": condition, "status": "HARNESS_FAILURE", "checks": checks, "fixture_hash": hashes}
    try:
        if not intact:
            raise RuntimeError("source or frozen fixture changed after freeze")
        if not checks["opencode_available"]:
            raise FileNotFoundError(f"OpenCode executable not found: {args.opencode}")
        if not checks["provider_credential_available"]:
            raise RuntimeError("UPSTAGE_API_KEY is not set")
        process, base_url = _start_server(frozen, directory, runtime, args)
        checks["input_ready"] = True
        request, response = _session_prompt(base_url, condition, "This is a harness preflight. Return one short acknowledgement and stop.", float(args.timeout))
        write_json(directory / "request.json", request)
        write_json(directory / "raw-response.json", response)
        checks["terminal_response"] = True
        if condition == "structured_intermediate":
            info = response["info"]
            structured = info.get("structured_output") if isinstance(info, dict) else None
            structured_error = info.get("structured_output_error") if isinstance(info, dict) else "missing info"
            checks["structured_output"] = structured is not None and not structured_error
            if not checks["structured_output"]:
                raise RuntimeError(f"structured output unavailable: {structured_error or 'missing info.structured_output'}")
        result.update(status="PASS", reason=None)
    except Exception as error:
        result["reason"] = str(error)
    finally:
        _stop_server(process)
    return result


def run_primary(condition: str, repeat: int, frozen: Path, args: argparse.Namespace) -> dict[str, object]:
    directory = args.run_root / condition / f"repeat-{repeat:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "server-stdout.log").touch()
    (directory / "server-stderr.log").touch()
    runtime = _runtime(f"{condition[:3]}-r{repeat}")
    process: subprocess.Popen[str] | None = None
    before_ok, before_hash = _fixture_integrity(frozen)
    row: dict[str, object] = {"condition": condition, "repeat": repeat, "fixture": FIXTURE, "status": "HARNESS_FAILURE", "fixture_hash_before": before_hash, "prompt_requests": 0}
    try:
        if not before_ok:
            raise RuntimeError("source or frozen fixture changed before trajectory")
        process, base_url = _start_server(frozen, directory, runtime, args)
        request, response = _session_prompt(base_url, condition, PROMPT, float(args.timeout))
        row["prompt_requests"] = 1
        write_json(directory / "request.json", request)
        write_json(directory / "raw-response.json", response)
        info = response["info"]
        if condition == "structured_intermediate":
            raw = info.get("structured_output") if isinstance(info, dict) else None
            finalization = finalize_structured(raw, directory)
        else:
            finalization = finalize_freeform(_freeform_text(response), directory)
        payload_path = directory / "final-output.yaml"
        if payload_path.is_file():
            payload = payload_path.read_text(encoding="utf-8")
            valid, validation_output = validate_canonical_yaml(payload)
            validation = {"valid": valid, "output": validation_output}
            score = score_final_payload(payload, FIXTURE)
            row["status"] = "PASS" if valid else "MODEL_FAILURE"
        else:
            validation = {"valid": False, "output": finalization.get("normalization_error")}
            score = {"eligible_for_accuracy_scoring": False, "reason": "no final payload"}
            row["status"] = "MODEL_FAILURE"
        write_json(directory / "validation.json", validation)
        write_json(directory / "semantic-score.json", score)
        row["finalization"] = finalization
    except Exception as error:
        row["reason"] = str(error)
        write_json(directory / "validation.json", {"valid": False, "harness_error": str(error)})
        write_json(directory / "semantic-score.json", {"eligible_for_accuracy_scoring": False, "harness_error": str(error)})
    finally:
        _stop_server(process)
    after_ok, after_hash = _fixture_integrity(frozen)
    row["fixture_hash_after"] = after_hash
    if not after_ok:
        row.update(status="HARNESS_FAILURE", reason="source or frozen fixture changed during trajectory")
    write_json(directory / "run.json", row)
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "aci-001-output-contract")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    args = parser.parse_args(argv)
    args.run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    freeze_input(args.run_root)
    frozen = args.run_root / "frozen-input" / "fixture"
    preflights = []
    for condition in CONDITIONS:
        result = preflight(condition, frozen, args)
        write_json(args.run_root / "preflight" / condition / "result.json", result)
        preflights.append(result)
    if any(item["status"] != "PASS" for item in preflights):
        report = summarize([], preflights)
        write_json(args.run_root / "preflight-summary.json", report)
        print(json.dumps({"run_root": str(args.run_root), **report}, ensure_ascii=False))
        return 2
    preflight_report = summarize([], preflights)
    write_json(args.run_root / "preflight-summary.json", preflight_report)
    if args.preflight_only:
        print(json.dumps({"run_root": str(args.run_root), **preflight_report}, ensure_ascii=False))
        return 0
    results = []
    for condition in CONDITIONS:
        for repeat in range(1, REPEATS + 1):
            results.append(run_primary(condition, repeat, frozen, args))
    report = summarize(results, preflights)
    write_json(args.run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(args.run_root), **report}, ensure_ascii=False))
    return 0 if report["classification"] != "HARNESS_FAILURE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
