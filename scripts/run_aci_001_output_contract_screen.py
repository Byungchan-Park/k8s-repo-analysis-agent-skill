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
from typing import Callable, Literal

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
FIXTURE_EVIDENCE = """Repository evidence for this run:

File: docker-compose.yml
```yaml
services:
  api:
    build: .
    command: python -m app.api
    ports: ["8000:8000"]
  worker:
    build: .
    command: python -m app.worker
    depends_on: [redis]
  redis:
    image: redis:7
```

File: app/api.py
```python
import os
print('long-running HTTP API on 8000 using ' + os.environ.get('REDIS_URL', 'redis'))
```

File: app/worker.py
```python
import os
print('long-running queue worker using ' + os.environ.get('REDIS_URL', 'redis'))
```

Required interpretation:
- Canonical IDs are part of the output contract; do not suffix, prefix, rename, or invent alternate node IDs.
- Use workload unit ids exactly `api` and `worker`; do not use `api-deployment`, `worker-deployment`, or other aliases.
- Use external dependency id exactly `redis`; do not use `redis-external`, `redis-service`, or image/version IDs.
- Use relationship endpoints exactly `api->redis` and `worker->redis`; relationship `source` must be one of the workload unit ids and `target` must be the dependency id.
- `api` and `worker` are separate independently deployable workload units because they have separate Compose services and distinct long-running commands.
- Both `api` and `worker` are Kubernetes `Deployment` workload units.
- `redis` is an external dependency, not an application workload unit, because it is image-only third-party infrastructure.
- If `redis` appears in `process_candidates`, mark it rejected and still include a valid `start_definition` object with status `not_applicable`, value null, rationale, and evidence.
- Preserve unknowns for replicas, resources, image name for application workloads, and health probes; do not invent them.
"""

PROMPT = (
    "Analyze this repository for Kubernetes deployment and produce a Deployment Model. "
    "Use the provided repository evidence as the complete evidence set. Return only the "
    "requested Deployment Model without commentary. Use exactly this canonical structure.\n\n"
    + FIXTURE_EVIDENCE
    + "\nCanonical output structure:\n\n"
    + (ROOT / "assets" / "deployment-model-template.yaml").read_text(encoding="utf-8")
)


def primary_prompt(
    condition: Literal["structured_intermediate", "freeform_normalized"]
) -> str:
    """Return the condition-specific primary task contract.

    Both conditions receive the same repository-analysis objective and template
    fields.  Only the transport representation differs: freeform emits the
    canonical YAML, while structured output populates the provider object and
    lets the runtime render YAML deterministically.
    """
    if condition == "freeform_normalized":
        return PROMPT
    return (
        "Analyze this repository for Kubernetes deployment and populate the supplied "
        "structured output object as the Deployment Model. Use the provided repository "
        "evidence as the complete evidence set and preserve exactly the same semantic "
        "fields represented by the canonical template below. Required result: use canonical IDs "
        "exactly api, worker, and redis; two workload_units with ids api and worker, both with "
        "workload_type.value Deployment; one external_dependencies entry with id redis; and "
        "relationships exactly api->redis and worker->redis. Do not render YAML, Markdown, or "
        "explanatory text; the runtime will render the structured object as canonical YAML after the response.\n\n"
        + FIXTURE_EVIDENCE
        + "\nCanonical output structure for field meanings:\n\n"
        + (ROOT / "assets" / "deployment-model-template.yaml").read_text(encoding="utf-8")
    )


def preflight_prompt(condition: Literal["structured_intermediate", "freeform_normalized"]) -> str:
    """Return the condition-specific, non-semantic harness preflight prompt."""
    if condition == "structured_intermediate":
        return (
            "This is a harness preflight, not an evaluation. Do not inspect the repository or use tools. "
            "Return only one JSON object with a deployment_model object containing exactly these fields: "
            "application, process_candidates, workload_units, relationships, external_dependencies, and model_status. "
            "Use this transport-only shape with empty placeholder values: "
            '{"deployment_model":{"application":{},"process_candidates":[],"workload_units":[],'
            '"relationships":[],"external_dependencies":[],"model_status":{}}}. '
            "Do not analyze or validate any deployment semantics."
        )
    return "This is a harness preflight. Do not inspect the repository or use tools. Return one short acknowledgement and stop."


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
    record["initial_snapshot_match"] = (
        record["source_fixture_sha256"] == record["frozen_fixture_sha256"]
        and record["source_truth_sha256"] == record["frozen_truth_sha256"]
    )
    write_json(frozen_root / "snapshot.json", record)
    if not record["initial_snapshot_match"]:
        raise RuntimeError("frozen input does not match its source")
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


def _frozen_truth_path(frozen: Path) -> Path:
    return frozen.parent / "ground-truth" / f"{FIXTURE}.json"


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


def semantic_contract_passes(score: dict[str, object]) -> bool:
    """Require the frozen-truth outcome, not only a schema-valid payload."""
    return (
        score.get("eligible_for_accuracy_scoring") is True
        and score.get("exact_workload_set_match") is True
        and score.get("controller_type_accuracy") == 1.0
        and score.get("exact_external_dependency_set_match") is True
        and score.get("exact_relationship_set_match") is True
        and score.get("unsupported_deployment_claim_count") == 0
    )


def semantic_contract_failure_reason(score: dict[str, object]) -> str:
    failed = []
    if score.get("exact_workload_set_match") is not True:
        failed.append("workload set")
    if score.get("controller_type_accuracy") != 1.0:
        failed.append("controller classification")
    if score.get("exact_external_dependency_set_match") is not True:
        failed.append("external dependency classification")
    if score.get("exact_relationship_set_match") is not True:
        failed.append("relationship set")
    if score.get("unsupported_deployment_claim_count") != 0:
        failed.append("unsupported deployment claims")
    return "semantic score did not preserve frozen truth: " + ", ".join(failed)


def apply_semantic_outcome_gate(valid: bool, score: dict[str, object]) -> tuple[str, str | None]:
    """Return the task outcome after schema and frozen-truth checks."""
    semantic_pass = valid and semantic_contract_passes(score)
    score["semantic_contract_pass"] = semantic_pass
    if semantic_pass:
        return "PASS", None
    reason = (
        semantic_contract_failure_reason(score)
        if valid
        else "canonical payload validation failed"
    )
    score.update(
        status="MODEL_FAILURE",
        eligible_for_accuracy_scoring=False,
        outcome_reason=reason,
    )
    return "MODEL_FAILURE", reason


def summarize(results: list[dict[str, object]], preflights: list[dict[str, object]]) -> dict[str, object]:
    preflight_statuses = {item.get("status") for item in preflights}
    failed_preflight = preflight_statuses != {"PASS"}
    if "HARNESS_FAILURE" in preflight_statuses or any(status not in {"PASS", "UNAVAILABLE"} for status in preflight_statuses):
        classification = "HARNESS_FAILURE"
    elif "UNAVAILABLE" in preflight_statuses:
        classification = "UNAVAILABLE"
    else:
        classification = "COMPLETE"
    eligible = [item for item in results if item.get("status") not in {"HARNESS_FAILURE", "UNAVAILABLE"}]
    report: dict[str, object] = {
        "classification": classification,
        "preflights": preflights,
        "scored_primary_trajectories": 0 if failed_preflight else len(eligible),
        "provider_call_cap": None,
    }
    if failed_preflight:
        report["results"] = []
        report["model_denominators"] = None
        return report
    report["results"] = results
    report["model_denominators"] = {
        condition: sum(item.get("condition") == condition for item in eligible)
        for condition in CONDITIONS
    }
    if any(item.get("status") == "HARNESS_FAILURE" for item in results):
        report["classification"] = "HARNESS_FAILURE"
    elif any(item.get("status") == "UNAVAILABLE" for item in results):
        report["classification"] = "UNAVAILABLE"
    elif any(item.get("status") != "PASS" for item in eligible):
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


def _session_prompt(
    base_url: str,
    condition: str,
    prompt: str,
    timeout: float,
    *,
    on_prompt_attempt: Callable[[], None] | None = None,
) -> tuple[dict[str, object], object]:
    session = _request(base_url, "POST", "/session", {}, timeout)
    if not isinstance(session, dict) or not isinstance(session.get("id"), str):
        raise RuntimeError(f"session API returned no session id: {session!r}")
    request: dict[str, object] = {
        "model": MODEL,
        "parts": [{"type": "text", "text": prompt}],
    }
    if condition == "structured_intermediate":
        request["format"] = structured_output_format()
    if on_prompt_attempt is not None:
        on_prompt_attempt()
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


def structured_response_object(info: object) -> dict[str, object] | None:
    """Select the provider structured object from OpenCode's terminal info."""
    if not isinstance(info, dict):
        return None
    current = info.get("structured")
    if isinstance(current, dict):
        return current
    legacy = info.get("structured_output")
    return legacy if isinstance(legacy, dict) else None


def preflight_response_error(condition: str, response: dict[str, object], *, fixture_intact: bool) -> str | None:
    """Return why a preflight response is not a successful terminal result."""
    if not fixture_intact:
        return "source or frozen fixture changed during preflight response"
    if response.get("error"):
        return f"session.prompt returned an error: {response['error']}"
    info = response.get("info")
    if not isinstance(info, dict):
        return "session.prompt returned no terminal message info"
    if info.get("error"):
        return f"session.prompt info.error: {info['error']}"
    successful_finishes = {"stop", "tool-calls"} if condition == "structured_intermediate" else {"stop"}
    if info.get("finish") not in successful_finishes:
        return f"session.prompt did not reach a successful terminal state: {info.get('finish')!r}"
    if condition == "structured_intermediate":
        if info.get("structured_output_error"):
            return f"structured output error: {info['structured_output_error']}"
        if structured_response_object(info) is None:
            return "info.structured or info.structured_output is not an object"
    elif not _freeform_text(response).strip():
        return "free-form preflight returned no textual terminal response"
    return None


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
    result: dict[str, object] = {"condition": condition, "status": "HARNESS_FAILURE", "checks": checks, "fixture_hash_before": hashes, "prompt_requests": 0}
    try:
        if not intact:
            raise RuntimeError("source or frozen fixture changed after freeze")
        if not checks["opencode_available"]:
            raise FileNotFoundError(f"OpenCode executable not found: {args.opencode}")
        if not checks["provider_credential_available"]:
            result.update(status="UNAVAILABLE", reason="UPSTAGE_API_KEY is not set")
            return result
        process, base_url = _start_server(frozen, directory, runtime, args)
        checks["input_ready"] = True
        try:
            request, response = _session_prompt(
                base_url,
                condition,
                preflight_prompt(condition),
                float(args.timeout),
                on_prompt_attempt=lambda: result.update(prompt_requests=int(result["prompt_requests"]) + 1),
            )
        finally:
            after_intact, after_hashes = _fixture_integrity(frozen)
            checks["fixture_integrity_after_response"] = after_intact
            result["fixture_hash_after_response"] = after_hashes
        write_json(directory / "request.json", request)
        write_json(directory / "raw-response.json", response)
        response_error = preflight_response_error(condition, response, fixture_intact=after_intact)
        if response_error is not None:
            raise RuntimeError(response_error)
        checks["terminal_response"] = True
        if condition == "structured_intermediate":
            checks["structured_output"] = True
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
    validation: dict[str, object] = {"valid": False, "harness_error": "trajectory did not complete"}
    score: dict[str, object] = {"status": "HARNESS_FAILURE", "eligible_for_accuracy_scoring": False, "harness_error": "trajectory did not complete"}
    try:
        if not before_ok:
            raise RuntimeError("source or frozen fixture changed before trajectory")
        process, base_url = _start_server(frozen, directory, runtime, args)
        request, response = _session_prompt(
            base_url,
            condition,
            primary_prompt(condition),
            float(args.timeout),
            on_prompt_attempt=lambda: row.update(prompt_requests=int(row["prompt_requests"]) + 1),
        )
        write_json(directory / "request.json", request)
        write_json(directory / "raw-response.json", response)
        info = response["info"]
        if condition == "structured_intermediate":
            raw = structured_response_object(info)
            finalization = finalize_structured(raw, directory)
        else:
            finalization = finalize_freeform(_freeform_text(response), directory)
        payload_path = directory / "final-output.yaml"
        if payload_path.is_file():
            payload = payload_path.read_text(encoding="utf-8")
            valid, validation_output = validate_canonical_yaml(payload)
            validation = {"valid": valid, "output": validation_output}
            score = score_final_payload(
                payload,
                FIXTURE,
                status="PASS" if valid else "MODEL_FAILURE",
                truth_path=_frozen_truth_path(frozen),
            )
            outcome_status, reason = apply_semantic_outcome_gate(valid, score)
            if reason is not None:
                row["reason"] = reason
            row["status"] = outcome_status
        else:
            validation = {"valid": False, "output": finalization.get("normalization_error")}
            score = {
                "status": "MODEL_FAILURE",
                "eligible_for_accuracy_scoring": False,
                "semantic_contract_pass": False,
                "reason": "no final payload",
            }
            row["status"] = "MODEL_FAILURE"
        row["finalization"] = finalization
    except Exception as error:
        row["reason"] = str(error)
        validation = {"valid": False, "harness_error": str(error)}
        score = {"status": row["status"], "eligible_for_accuracy_scoring": False, "harness_error": str(error)}
    finally:
        _stop_server(process)
    after_ok, after_hash = _fixture_integrity(frozen)
    row["fixture_hash_after"] = after_hash
    if not after_ok:
        row.update(status="HARNESS_FAILURE", reason="source or frozen fixture changed during trajectory")
        score.update(status="HARNESS_FAILURE", eligible_for_accuracy_scoring=False, harness_error=row["reason"])
    write_json(directory / "validation.json", validation)
    write_json(directory / "semantic-score.json", score)
    write_json(directory / "run.json", row)
    return row


def rescore_saved_run(run_root: Path) -> dict[str, object]:
    """Reapply the outcome gate to saved primary artifacts without provider calls."""
    run_root = Path(run_root)
    preflights = [
        json.loads((run_root / "preflight" / condition / "result.json").read_text(encoding="utf-8"))
        for condition in CONDITIONS
    ]
    results: list[dict[str, object]] = []
    for condition in CONDITIONS:
        for repeat in range(1, REPEATS + 1):
            directory = run_root / condition / f"repeat-{repeat:02d}"
            row = json.loads((directory / "run.json").read_text(encoding="utf-8"))
            original_status = row.get("status")
            if original_status in {"HARNESS_FAILURE", "UNAVAILABLE"}:
                results.append(row)
                continue
            payload_path = directory / "final-output.yaml"
            if payload_path.is_file():
                payload = payload_path.read_text(encoding="utf-8")
                valid, validation_output = validate_canonical_yaml(payload)
                validation = {"valid": valid, "output": validation_output}
                score = score_final_payload(
                    payload,
                    FIXTURE,
                    status="PASS" if valid else "MODEL_FAILURE",
                    truth_path=run_root / "frozen-input" / "ground-truth" / f"{FIXTURE}.json",
                )
                status, reason = apply_semantic_outcome_gate(valid, score)
            else:
                validation = {"valid": False, "output": "no final payload"}
                score = {
                    "status": "MODEL_FAILURE",
                    "eligible_for_accuracy_scoring": False,
                    "semantic_contract_pass": False,
                    "reason": "no final payload",
                }
                status, reason = "MODEL_FAILURE", "no final payload"
            row.setdefault("original_runtime_status", original_status)
            row["status"] = status
            row["post_run_rescore"] = {
                "method": "schema_and_frozen_truth_outcome_gate",
                "provider_calls": 0,
            }
            if reason is None:
                row.pop("reason", None)
            else:
                row["reason"] = reason
            write_json(directory / "validation.json", validation)
            write_json(directory / "semantic-score.json", score)
            write_json(directory / "run.json", row)
            results.append(row)
    report = summarize(results, preflights)
    report["post_run_rescore"] = {
        "method": "schema_and_frozen_truth_outcome_gate",
        "provider_calls": 0,
    }
    write_json(run_root / "run-summary.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument(
        "--rescore-run",
        type=Path,
        metavar="RUN_ROOT",
        help="reapply the deterministic outcome gate to a saved run without provider calls",
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "aci-001-output-contract")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    args = parser.parse_args(argv)
    if args.rescore_run is not None:
        report = rescore_saved_run(args.rescore_run)
        print(json.dumps({"run_root": str(args.rescore_run), **report}, ensure_ascii=False))
        return 0 if report["classification"] != "HARNESS_FAILURE" else 2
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
