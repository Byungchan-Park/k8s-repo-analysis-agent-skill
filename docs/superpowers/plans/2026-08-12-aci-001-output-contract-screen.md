# ACI-001 Output Contract Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a preflight-gated Solar screen that compares four scored, one-turn Deployment Model trajectories: structured intermediate output versus narrowly normalized free-form YAML.

**Architecture:** Put all deterministic output-boundary rules in a small Python module: it may accept raw YAML unchanged, remove one complete outer Markdown YAML fence, or reject the payload; it never repairs semantics. The runner starts an isolated OpenCode headless server for both conditions, freezes one local `api-worker` fixture and its ground truth before preflight, and calls the same server session API for either a plain prompt or a schema-constrained intermediate object. It writes raw response, final YAML, validation, traces, and observed retry metadata separately.

**Tech Stack:** Python 3 standard library, PyYAML already used by the repository, existing `scripts/validate_deployment_model.py`, existing `scripts/score_ablation.py`, Windows `pywinpty`/OpenCode host execution.

## Execution outcome — 2026-08-12

**Completed; no output-path candidate selected.** Both host-only preflights
passed, followed by exactly four primary trajectories (two per condition),
with no repair prompt. `structured_intermediate` produced 2/2 schema-valid
final YAML payloads and `freeform_normalized` produced 1/2, but both produced
0/2 semantically exact Deployment Models.

The run initially exposed a runner defect: schema-valid YAML was marked
`PASS` before frozen-truth semantics were checked. The final runner gates
success on exact workload, controller, and external-dependency matches, and a
zero-provider-call rescore updated the retained report without replacing raw
responses. Primary traces did not contain repository-read/search tool events,
so the experiment cannot isolate serialization from evidence acquisition.

Result: keep both implementation paths unpromoted; do not infer any MCP,
harness, Pi, or generalization decision. See the ACI-001 ticket and
`artifacts/runs/aci-001-output-contract/20260812T132529Z/` for the frozen
evidence.

The checkboxes below are the approved historical implementation plan; the
execution outcome above is the authoritative completion record.

## Global Constraints

- Run live OpenCode preflights and scored trajectories only in host execution, never in the managed sandbox.
- Use `artifacts/a01rt` as the short disposable runtime root; do not modify `SKILL.md`.
- Freeze and hash the `fixtures/api-worker` copy and `evals/ground-truth/api-worker.json` before either preflight starts.
- Run one condition-specific preflight for `structured_intermediate` and one for `freeform_normalized`; start no scored trajectory unless both pass.
- The scored matrix is exactly four primary trajectories, two per condition; it is not a four-provider-call cap.
- Set the structured-output request's `retryCount` to `0`; record the configured value and any retry/attempt field exposed by OpenCode, without inventing unobservable provider-call counts.
- Do not send a validator, repair, correction, or retry prompt after a scored response fails.
- Treat OpenCode/version/schema transport failures as `HARNESS_FAILURE` or `UNAVAILABLE`, exclude them from model-performance denominators, and do not aggregate a partial matrix.
- Do not claim repository-shape generalization, MCP suitability, or Pi/harness superiority from this screen.

---

## File Structure

- Create: `scripts/aci_001_output_contract.py` — deterministic YAML envelope normalization, JSON-to-YAML renderer, existing-validator adapter, schema request builder, and final semantic-score adapter.
- Create: `scripts/test_aci_001_output_contract.py` — unit tests for every accepted and rejected payload shape, deterministic rendering, request shape, and selection summary.
- Create: `scripts/run_aci_001_output_contract_screen.py` — isolated OpenCode server lifecycle, frozen inputs, condition preflights, four-trajectory gate, artifact retention, and report writing.
- Create: `docs/superpowers/plans/2026-08-12-aci-001-output-contract-screen.md` — this approved implementation and verification plan.

### Task 1: Deterministic free-form boundary

**Files:**
- Create: `scripts/test_aci_001_output_contract.py`
- Create: `scripts/aci_001_output_contract.py`

**Interfaces:**
- Produces `normalize_freeform_yaml(text: str) -> tuple[str | None, str, str | None]`, returning `(payload, rule, error)`.
- `payload` is the original text for `RAW_VALID_YAML`, the content inside one complete outer YAML fence for `SINGLE_OUTER_YAML_FENCE`, or `None` for `REJECTED`.
- Consumes no model output other than the raw response string and does not insert, delete, or rewrite YAML content other than the fence delimiters.

- [ ] **Step 1: Write the failing tests**

```python
def test_normalize_accepts_valid_yaml_without_rewriting():
    raw = "deployment_model:\n  application: {name: api}\n"
    payload, rule, error = contract.normalize_freeform_yaml(raw)
    self.assertEqual(payload, raw)
    self.assertEqual(rule, "RAW_VALID_YAML")
    self.assertIsNone(error)

def test_normalize_removes_one_complete_outer_yaml_fence():
    raw = "```yaml\ndeployment_model:\n  application: {name: api}\n```\n"
    payload, rule, error = contract.normalize_freeform_yaml(raw)
    self.assertEqual(payload, "deployment_model:\n  application: {name: api}\n")
    self.assertEqual(rule, "SINGLE_OUTER_YAML_FENCE")
    self.assertIsNone(error)

def test_normalize_rejects_prose_outside_the_fence():
    raw = "Here is the model:\n```yaml\ndeployment_model: {}\n```\n"
    payload, rule, error = contract.normalize_freeform_yaml(raw)
    self.assertIsNone(payload)
    self.assertEqual(rule, "REJECTED")
    self.assertIn("outside", error)
```

- [ ] **Step 2: Run the focused test and verify the expected RED failure**

Run: `python -m unittest scripts.test_aci_001_output_contract -v`

Expected: FAIL because `aci_001_output_contract` and `normalize_freeform_yaml` do not exist yet.

- [ ] **Step 3: Implement the smallest deterministic normalizer**

```python
def normalize_freeform_yaml(text: str) -> tuple[str | None, str, str | None]:
    if _yaml_document(text):
        return text, "RAW_VALID_YAML", None
    match = _OUTER_YAML_FENCE.fullmatch(text)
    if match is None:
        return None, "REJECTED", "payload contains content outside one complete outer YAML fence"
    payload = match.group("payload")
    if not _yaml_document(payload):
        return None, "REJECTED", "fenced payload is not valid YAML"
    return payload, "SINGLE_OUTER_YAML_FENCE", None
```

Use a `re.fullmatch` pattern that accepts only an optional BOM/whitespace, one opening ````yaml` or ````yml` fence, one closing fence, and trailing whitespace. `_yaml_document` must use `yaml.safe_load_all` and require exactly one document so `---` multi-document output is rejected.

- [ ] **Step 4: Run the focused test and verify GREEN**

Run: `python -m unittest scripts.test_aci_001_output_contract -v`

Expected: PASS for raw YAML, one outer fence, prose rejection, malformed YAML rejection, and multiple-document rejection.

- [ ] **Step 5: Commit the deterministic boundary**

```bash
git add scripts/aci_001_output_contract.py scripts/test_aci_001_output_contract.py
git commit -m "feat: add deterministic output contract boundary"
```

### Task 2: Structured intermediate rendering and canonical validation

**Files:**
- Modify: `scripts/test_aci_001_output_contract.py`
- Modify: `scripts/aci_001_output_contract.py`

**Interfaces:**
- Produces `structured_output_format() -> dict[str, object]`, an OpenCode `format` object with `type: "json_schema"`, a top-level `deployment_model` object, all six canonical required fields, and `retryCount: 0`.
- Produces `render_structured_intermediate(value: dict[str, object]) -> str`, which renders the returned object with `yaml.safe_dump(sort_keys=False, allow_unicode=True)` and never asks a model to emit YAML.
- Produces `validate_canonical_yaml(payload: str) -> tuple[bool, str]`, which writes a temporary candidate and invokes the existing `validate_deployment_model.py` without mutating the fixture.
- Produces `score_final_payload(payload: str, fixture: str) -> dict[str, object]`, reusing `score_ablation`'s parsing and alias rules against frozen `evals/ground-truth/<fixture>.json`.

- [ ] **Step 1: Write the failing tests**

```python
def test_structured_request_requires_canonical_top_level_fields():
    output_format = contract.structured_output_format()
    self.assertEqual(output_format["type"], "json_schema")
    self.assertEqual(output_format["retryCount"], 0)
    required = output_format["schema"]["properties"]["deployment_model"]["required"]
    self.assertEqual(required, ["application", "process_candidates", "workload_units", "relationships", "external_dependencies", "model_status"])

def test_structured_intermediate_is_rendered_as_plain_yaml():
    payload = contract.render_structured_intermediate({"deployment_model": {"application": {"name": "api"}}})
    self.assertTrue(payload.startswith("deployment_model:\n"))
    self.assertNotIn("```", payload)

def test_validator_reports_the_existing_schema_error():
    valid, error = contract.validate_canonical_yaml("deployment_model: {}\n")
    self.assertFalse(valid)
    self.assertIn("missing application", error)
```

- [ ] **Step 2: Run the focused test and verify the expected RED failure**

Run: `python -m unittest scripts.test_aci_001_output_contract -v`

Expected: FAIL because the structured format, renderer, and validator adapter do not exist yet.

- [ ] **Step 3: Implement the smallest structured boundary**

```python
def structured_output_format() -> dict[str, object]:
    fields = ["application", "process_candidates", "workload_units", "relationships", "external_dependencies", "model_status"]
    return {
        "type": "json_schema",
        "retryCount": 0,
        "schema": {
            "type": "object",
            "properties": {"deployment_model": {"type": "object", "required": fields, "additionalProperties": True}},
            "required": ["deployment_model"],
            "additionalProperties": False,
        },
    }
```

Use the existing validator as the final authority: the lightweight transport schema guarantees an object envelope and top-level shape, while `validate_deployment_model.py` enforces the repository's canonical model rules. Retain the original structured object as JSON alongside the rendered YAML.

- [ ] **Step 4: Run the focused test and verify GREEN**

Run: `python -m unittest scripts.test_aci_001_output_contract -v`

Expected: PASS; the renderer emits no Markdown fence, the required keys are exposed to OpenCode, and the validator returns its unaltered error text.

- [ ] **Step 5: Commit the structured boundary**

```bash
git add scripts/aci_001_output_contract.py scripts/test_aci_001_output_contract.py
git commit -m "feat: add structured intermediate output contract"
```

### Task 3: Preflight-gated four-trajectory screen

**Files:**
- Modify: `scripts/test_aci_001_output_contract.py`
- Create: `scripts/run_aci_001_output_contract_screen.py`

**Interfaces:**
- CLI: `python scripts/run_aci_001_output_contract_screen.py [--preflight-only] [--output-dir PATH] [--timeout SECONDS] [--opencode PATH]`.
- `freeze_input(run_root: Path) -> dict[str, object]` copies `fixtures/api-worker` and its ground truth beneath `run_root/frozen-input/`, returns SHA-256 snapshots, and rejects source changes before each condition.
- `preflight(condition: Literal["structured_intermediate", "freeform_normalized"], frozen: Path, args) -> dict[str, object]` launches a fresh isolated `opencode serve` process, verifies input readiness and a terminal response, and for the structured condition requires the current `info.structured` object (or legacy `info.structured_output`) with no structured-output error.
- `run_primary(condition: str, repeat: int, ...) -> dict[str, object]` sends exactly one `session.prompt` request, stores raw response before the deterministic finalization path, then stores final YAML and score.
- `summarize(results: list[dict[str, object]], preflights: list[dict[str, object]]) -> dict[str, object]` never computes model denominators when a preflight is not `PASS`.

- [ ] **Step 1: Write the failing runner tests**

```python
def test_preflight_failure_blocks_the_scored_matrix():
    report = runner.summarize([], [{"condition": "structured_intermediate", "status": "HARNESS_FAILURE"}])
    self.assertEqual(report["classification"], "HARNESS_FAILURE")
    self.assertEqual(report["scored_primary_trajectories"], 0)

def test_four_primary_trajectories_are_not_reported_as_four_provider_calls():
    report = runner.summarize(
        [{"condition": "structured_intermediate", "status": "PASS"}] * 2
        + [{"condition": "freeform_normalized", "status": "PASS"}] * 2,
        [{"condition": "structured_intermediate", "status": "PASS"}, {"condition": "freeform_normalized", "status": "PASS"}],
    )
    self.assertEqual(report["scored_primary_trajectories"], 4)
    self.assertEqual(report["provider_call_cap"], None)

def test_freeform_result_keeps_raw_and_normalized_payloads_separate(tmp_path):
    result = runner.finalize_freeform("```yaml\ndeployment_model: {}\n```\n", tmp_path)
    self.assertTrue((tmp_path / "raw-output.txt").is_file())
    self.assertTrue((tmp_path / "final-output.yaml").is_file())
    self.assertEqual(result["normalization_rule"], "SINGLE_OUTER_YAML_FENCE")
```

- [ ] **Step 2: Run the focused runner test and verify the expected RED failure**

Run: `python -m unittest scripts.test_aci_001_output_contract -v`

Expected: FAIL because `run_aci_001_output_contract_screen` and its report/finalization functions do not exist yet.

- [ ] **Step 3: Implement the isolated runner**

Implement the runner with these fixed behaviors:

```python
CONDITIONS = ("structured_intermediate", "freeform_normalized")
REPEATS = 2
FIXTURE = "api-worker"

for condition in CONDITIONS:
    result = preflight(condition, frozen_fixture, args)
    write_json(run_root / "preflight" / condition / "result.json", result)
if any(item["status"] != "PASS" for item in preflights):
    write_json(run_root / "preflight-summary.json", summarize([], preflights))
    return 2

for condition in CONDITIONS:
    for repeat in range(1, REPEATS + 1):
        results.append(run_primary(condition, repeat, frozen_fixture, args))
```

For both conditions, start `opencode serve` in a new short runtime directory,
wait for its local health endpoint, create one session, and send one prompt with
the same canonical Deployment Model request and model `{providerID: "upstage",
modelID: "solar-pro2"}`. The structured request alone adds
`format=structured_output_format()`. If the installed OpenCode server
does not expose the session API or rejects `format`, preserve its response
and server logs, emit `HARNESS_FAILURE`, and do not start the matrix.

For free-form output, write `raw-output.txt` before calling
`normalize_freeform_yaml`; only a returned payload is written as
`final-output.yaml`. For structured output, write `raw-structured-output.json`
and the rendered `final-output.yaml`. Both paths run
`validate_canonical_yaml` and `score_final_payload`; a validation failure is a
model failure and receives no correction prompt. Every run directory contains
`run.json`, `validation.json`, `semantic-score.json`, server stderr/stdout, and
the immutable fixture hash recorded before and after the trajectory.

- [ ] **Step 4: Run all deterministic tests and the dry preflight path**

Run: `python -m unittest scripts.test_aci_001_output_contract scripts.test_ablation -v`

Expected: PASS with no provider invocation.

Run: `python scripts/run_aci_001_output_contract_screen.py --preflight-only --opencode does-not-exist`

Expected: exit code `2`; `preflight-summary.json` contains two
`HARNESS_FAILURE` records and `scored_primary_trajectories: 0`.

- [ ] **Step 5: Commit the runner and deterministic verification**

```bash
git add scripts/aci_001_output_contract.py scripts/test_aci_001_output_contract.py scripts/run_aci_001_output_contract_screen.py
git commit -m "feat: add ACI-001 output contract screen"
```

### Task 4: Host preflight and live-screen evidence

**Files:**
- Create at execution time: `artifacts/runs/aci-001-output-contract/<timestamp>/preflight-summary.json`
- Create at execution time: `artifacts/runs/aci-001-output-contract/<timestamp>/run-summary.json`
- Modify: `docs/superpowers/reviews/2026-08-12-aci-tool-design/tickets/ACI-001-output-contract.md`

**Interfaces:**
- Consumes the committed runner from Task 3 and the exact frozen input it writes.
- Produces no production Skill or MCP changes.

- [ ] **Step 1: Run the required host-only preflight**

Run outside the managed sandbox: `python scripts/run_aci_001_output_contract_screen.py --preflight-only`

Expected: one `PASS` record for each condition, with isolated runtime, fixture hash, OpenCode input readiness, terminal response, and structured output object recorded.

- [ ] **Step 2: Stop if preflight does not pass**

If either condition reports `HARNESS_FAILURE` or `UNAVAILABLE`, retain the
preflight evidence, make no scored call, and update the ticket only with the
blocking harness fact. Do not interpret this as Solar performance.

- [ ] **Step 3: Run the four scored primary trajectories only after both preflights pass**

Run outside the managed sandbox: `python scripts/run_aci_001_output_contract_screen.py`

Expected: two `structured_intermediate` and two `freeform_normalized` result
directories; no repair prompt; raw and final payloads retained separately.

- [ ] **Step 4: Verify, classify, and record the bounded result**

Run: `python -m unittest scripts.test_aci_001_output_contract scripts.test_ablation -v`

Run: `git diff --check`

Read `preflight-summary.json` and `run-summary.json`. Update the ticket with
only the observed classification: provisional candidate, inconclusive,
`HARNESS_FAILURE`, or `UNAVAILABLE`. Do not claim generalization or approve
production implementation from this single-fixture screen.

- [ ] **Step 5: Commit the frozen report and ticket update**

```bash
git add artifacts/runs/aci-001-output-contract docs/superpowers/reviews/2026-08-12-aci-tool-design/tickets/ACI-001-output-contract.md
git commit -m "docs: record ACI-001 output contract screen"
```

## Self-Review

- Spec coverage: Tasks 1–2 implement the two deterministic output paths. Task 3 enforces frozen input, separate raw/final outputs, condition-specific preflight gating, exactly four scored primary trajectories, and no repair. Task 4 preserves the required host-execution evidence and bounds the resulting decision.
- Placeholder scan: no task uses deferred implementation language; function signatures, test cases, command lines, result states, and artifact paths are explicit.
- Type consistency: `normalize_freeform_yaml`, `structured_output_format`, `render_structured_intermediate`, `validate_canonical_yaml`, and `score_final_payload` are defined in Task 1–2 and consumed by Task 3. `summarize` and `finalize_freeform` are defined in Task 3 and used by its tests.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-08-12-aci-001-output-contract-screen.md`.

1. **Subagent-Driven** — dispatch a fresh worker for each task and review between tasks.
2. **Inline Execution** — execute the plan in this session, with checkpoints between tasks.
