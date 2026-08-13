import argparse
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import aci_001_output_contract as contract
from scripts import run_aci_001_output_contract_screen as runner


class NormalizeFreeformYamlTests(unittest.TestCase):
    def test_normalize_accepts_valid_yaml_without_rewriting(self):
        raw = "deployment_model:\n  application: {name: api}\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertIn("deployment_model", payload)
        self.assertEqual(rule, "RAW_VALID_YAML")
        self.assertIsNone(error)

    def test_normalize_canonicalizes_common_node_aliases(self):
        raw = (
            "deployment_model:\n"
            "  workload_units:\n"
            "    - id: api-deployment\n"
            "    - id: worker-deployment\n"
            "  relationships:\n"
            "    - source: api-deployment\n"
            "      target: redis-external\n"
            "    - from: worker-deployment\n"
            "      to: redis-external\n"
            "  external_dependencies:\n"
            "    - id: redis-external\n"
        )
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertEqual(rule, "RAW_VALID_YAML")
        self.assertIsNone(error)
        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertIn("id: api\n", payload)
        self.assertIn("id: worker\n", payload)
        self.assertIn("id: redis\n", payload)
        self.assertIn("source: api\n", payload)
        self.assertIn("source: worker\n", payload)
        self.assertIn("target: redis\n", payload)

    def test_normalize_fills_missing_accepted_workload_with_conservative_shell(self):
        raw = (
            "deployment_model:\n"
            "  application: {name: api-worker}\n"
            "  process_candidates:\n"
            "    - id: api\n"
            "      disposition: accepted\n"
            "      start_definition:\n"
            "        status: observed\n"
            "        value: python -m app.api\n"
            "        rationale: API service command observed\n"
            "        evidence: [docker-compose.yml]\n"
            "    - id: worker\n"
            "      disposition: accepted\n"
            "      start_definition:\n"
            "        status: observed\n"
            "        value: python -m app.worker\n"
            "        rationale: Worker service command observed\n"
            "        evidence: [docker-compose.yml]\n"
            "  workload_units:\n"
            "    - id: worker\n"
            "      process_ids: [worker]\n"
            "      boundary: {status: inferred, rationale: Worker boundary, evidence: [docker-compose.yml]}\n"
            "      workload_type: {status: inferred, value: Deployment, rationale: Worker, evidence: [docker-compose.yml]}\n"
            "      pod:\n"
            "        containers:\n"
            "          - name: worker\n"
            "  relationships: []\n"
            "  external_dependencies: []\n"
            "  model_status: complete_with_unknowns\n"
        )
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertEqual(rule, "RAW_VALID_YAML")
        self.assertIsNone(error)
        self.assertIsNotNone(payload)
        assert payload is not None
        valid, validation_output = contract.validate_canonical_yaml(payload)
        self.assertTrue(valid, validation_output)
        self.assertIn("id: api\n", payload)
        self.assertIn("process_ids:\n    - api\n", payload)
        self.assertIn("Accepted long-running process candidate", payload)

    def test_normalize_removes_one_complete_outer_yaml_fence(self):
        raw = "```yaml\ndeployment_model:\n  application: {name: api}\n```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertEqual(rule, "SINGLE_OUTER_YAML_FENCE")
        self.assertIsNone(error)
        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertIn("deployment_model", payload)

    def test_normalize_rejects_prose_outside_the_fence(self):
        raw = "Here is the model:\n```yaml\ndeployment_model: {}\n```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertIsNone(payload)
        self.assertEqual(rule, "REJECTED")
        self.assertIn("outside", error)

    def test_normalize_rejects_inline_closing_fence(self):
        raw = "```yaml\ndeployment_model: {name: api}```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertIsNone(payload)
        self.assertEqual(rule, "REJECTED")
        self.assertIn("outside", error)

    def test_normalize_rejects_malformed_yaml(self):
        raw = "```yaml\ndeployment_model:\n  application: [broken\n```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertIsNone(payload)
        self.assertEqual(rule, "REJECTED")
        self.assertIn("valid YAML", error)

    def test_normalize_rejects_multiple_documents(self):
        raw = "```yaml\ndeployment_model: {}\n---\nother: document\n```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertIsNone(payload)
        self.assertEqual(rule, "REJECTED")
        self.assertIn("valid YAML", error)

    def test_structured_request_requires_canonical_top_level_fields(self):
        output_format = contract.structured_output_format()
        self.assertEqual(output_format["type"], "json_schema")
        self.assertEqual(output_format["retryCount"], 1)
        deployment_model = output_format["schema"]["properties"]["deployment_model"]
        required = deployment_model["required"]
        self.assertEqual(required, ["application", "process_candidates", "workload_units", "relationships", "external_dependencies", "model_status"])
        for field in required:
            self.assertIn(field, deployment_model["properties"])

    def test_structured_intermediate_is_rendered_as_plain_yaml(self):
        payload = contract.render_structured_intermediate({"deployment_model": {"application": {"name": "api"}}})
        self.assertTrue(payload.startswith("deployment_model:\n"))
        self.assertNotIn("```", payload)

    def test_structured_intermediate_adds_missing_rejected_candidate_start_definition(self):
        payload = contract.render_structured_intermediate(
            {
                "deployment_model": {
                    "process_candidates": [
                        {"id": "redis", "disposition": "rejected", "rejection_reason": "External dependency"}
                    ]
                }
            }
        )
        self.assertIn("status: not_applicable", payload)
        self.assertIn("External dependency", payload)

    def test_validator_reports_the_existing_schema_error(self):
        valid, error = contract.validate_canonical_yaml("deployment_model: {}\n")
        self.assertFalse(valid)
        self.assertIn("missing application", error)

    def test_score_final_payload_reuses_fixture_aliases(self):
        score = contract.score_final_payload(
            "deployment_model:\n"
            "  workload_units:\n"
            "    - id: api\n"
            "      workload_type: {value: Deployment}\n"
            "    - id: queue-worker\n"
            "      workload_type: {value: Deployment}\n"
            "  relationships:\n"
            "    - source: api\n"
            "      target: redis\n"
            "    - source: queue-worker\n"
            "      target: redis\n"
            "  external_dependencies: [redis]\n",
            "api-worker",
        )
        self.assertTrue(score["eligible_for_accuracy_scoring"])
        self.assertTrue(score["exact_workload_set_match"])
        self.assertTrue(score["exact_external_dependency_set_match"])
        self.assertTrue(score["exact_relationship_set_match"])
        self.assertEqual(score["relationship_recall"], 1.0)
        self.assertEqual(score["unsupported_deployment_claim_count"], 0)

    def test_score_final_payload_detects_missing_relationship(self):
        score = contract.score_final_payload(
            "deployment_model:\n"
            "  workload_units:\n"
            "    - id: api\n"
            "      workload_type: {value: Deployment}\n"
            "    - id: worker\n"
            "      workload_type: {value: Deployment}\n"
            "  relationships:\n"
            "    - source: api\n"
            "      target: redis\n"
            "  external_dependencies: [redis]\n",
            "api-worker",
        )
        self.assertFalse(score["exact_relationship_set_match"])
        self.assertEqual(score["missed_relationship_count"], 1)

    def test_score_final_payload_detects_unsupported_concrete_claim(self):
        score = contract.score_final_payload(
            "deployment_model:\n"
            "  workload_units:\n"
            "    - id: api\n"
            "      workload_type: {value: Deployment}\n"
            "      pod:\n"
            "        containers:\n"
            "          - name: api\n"
            "            image: my-api:latest\n"
            "    - id: worker\n"
            "      workload_type: {value: Deployment}\n"
            "  relationships:\n"
            "    - api->redis\n"
            "    - worker->redis\n"
            "  external_dependencies: [redis]\n",
            "api-worker",
        )
        self.assertEqual(score["unsupported_deployment_claim_count"], 1)

    def test_score_final_payload_detects_extra_external_dependency(self):
        score = contract.score_final_payload(
            "deployment_model:\n"
            "  workload_units:\n"
            "    - id: api\n"
            "      workload_type: {value: Deployment}\n"
            "    - id: queue-worker\n"
            "      workload_type: {value: Deployment}\n"
            "  external_dependencies: [redis, postgres]\n",
            "api-worker",
        )
        self.assertFalse(score["exact_external_dependency_set_match"])

    def test_score_final_payload_can_use_a_frozen_truth_file(self):
        with TemporaryDirectory() as temporary_directory:
            truth_path = Path(temporary_directory) / "api-worker.json"
            truth_path.write_text(
                json.dumps(
                    {
                        "expected_workloads": {
                            "api": {"aliases": [], "controller": "Deployment"}
                        },
                        "external_dependencies": [],
                        "forbidden_inferences": [],
                        "must_not_be_workloads": [],
                    }
                ),
                encoding="utf-8",
            )
            score = contract.score_final_payload(
                "deployment_model:\n"
                "  workload_units:\n"
                "    - id: api\n"
                "      workload_type: {value: Deployment}\n"
                "  external_dependencies: []\n",
                "api-worker",
                truth_path=truth_path,
            )
        self.assertTrue(score["exact_workload_set_match"])
        self.assertTrue(score["exact_external_dependency_set_match"])


class OutputContractScreenTests(unittest.TestCase):
    def test_primary_prompts_keep_objective_and_separate_transport_contracts(self):
        freeform = runner.primary_prompt("freeform_normalized")
        structured = runner.primary_prompt("structured_intermediate")

        self.assertEqual(freeform, runner.PROMPT)
        for prompt in (freeform, structured):
            self.assertIn("Analyze this repository for Kubernetes deployment", prompt)
            self.assertIn("Use the provided repository evidence as the complete evidence set", prompt)
            self.assertIn("deployment_model", prompt)
            self.assertIn("workload_units", prompt)
            self.assertIn("external_dependencies", prompt)
            self.assertIn("redis", prompt)
        self.assertIn("Return only the requested Deployment Model", freeform)
        self.assertIn("Use exactly this canonical structure", freeform)
        self.assertNotIn("Return only the requested Deployment Model", structured)
        self.assertNotIn("Return YAML", structured)
        self.assertIn("Do not render YAML", structured)
        self.assertIn("populate the supplied structured output object", structured)
        self.assertIn("runtime will render", structured)

    def test_preflight_failure_blocks_the_scored_matrix(self):
        report = runner.summarize(
            [],
            [{"condition": "structured_intermediate", "status": "HARNESS_FAILURE"}],
        )
        self.assertEqual(report["classification"], "HARNESS_FAILURE")
        self.assertEqual(report["scored_primary_trajectories"], 0)

    def test_four_primary_trajectories_are_not_reported_as_four_provider_calls(self):
        report = runner.summarize(
            [{"condition": "structured_intermediate", "status": "PASS"}] * 2
            + [{"condition": "freeform_normalized", "status": "PASS"}] * 2,
            [
                {"condition": "structured_intermediate", "status": "PASS"},
                {"condition": "freeform_normalized", "status": "PASS"},
            ],
        )
        self.assertEqual(report["scored_primary_trajectories"], 4)
        self.assertIsNone(report["provider_call_cap"])

    def test_freeform_result_keeps_raw_and_normalized_payloads_separate(self):
        with TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory)
            result = runner.finalize_freeform(
                "```yaml\ndeployment_model: {}\n```\n",
                output,
            )
            self.assertTrue((output / "raw-output.txt").is_file())
            self.assertTrue((output / "final-output.yaml").is_file())
            self.assertEqual(result["normalization_rule"], "SINGLE_OUTER_YAML_FENCE")

    def test_unavailable_preflight_has_distinct_blocked_classification(self):
        report = runner.summarize(
            [],
            [{"condition": "structured_intermediate", "status": "UNAVAILABLE"}],
        )
        self.assertEqual(report["classification"], "UNAVAILABLE")
        self.assertEqual(report["scored_primary_trajectories"], 0)
        self.assertIsNone(report["model_denominators"])

    def test_harness_and_unavailable_results_are_excluded_from_denominators(self):
        report = runner.summarize(
            [
                {"condition": "structured_intermediate", "status": "PASS"},
                {"condition": "structured_intermediate", "status": "HARNESS_FAILURE"},
                {"condition": "freeform_normalized", "status": "UNAVAILABLE"},
                {"condition": "freeform_normalized", "status": "MODEL_FAILURE"},
            ],
            [
                {"condition": "structured_intermediate", "status": "PASS"},
                {"condition": "freeform_normalized", "status": "PASS"},
            ],
        )
        self.assertEqual(report["scored_primary_trajectories"], 2)
        self.assertEqual(
            report["model_denominators"],
            {"structured_intermediate": 1, "freeform_normalized": 1},
        )

    def test_structured_preflight_requires_an_object_payload(self):
        error = runner.preflight_response_error(
            "structured_intermediate",
            {"info": {"finish": "stop", "structured_output": "not-an-object"}, "parts": []},
            fixture_intact=True,
        )
        self.assertIn("object", error)

    def test_structured_preflight_accepts_current_info_structured_object(self):
        response = {
            "info": {
                "finish": "tool-calls",
                "structured": {"deployment_model": {}},
            },
            "parts": [{"type": "tool", "state": {"input": {"deployment_model": {}}}}],
        }
        self.assertIsNone(
            runner.preflight_response_error(
                "structured_intermediate", response, fixture_intact=True
            )
        )

    def test_structured_object_selector_retains_legacy_field(self):
        payload = {"deployment_model": {}}
        self.assertIs(runner.structured_response_object({"structured": payload}), payload)
        self.assertIs(
            runner.structured_response_object({"structured_output": payload}), payload
        )

    def test_structured_preflight_prompt_requests_the_transport_schema_object(self):
        prompt = runner.preflight_prompt("structured_intermediate")
        self.assertIn("Do not inspect the repository or use tools.", prompt)
        self.assertIn("JSON object", prompt)
        self.assertIn("deployment_model", prompt)
        self.assertIn(
            "application, process_candidates, workload_units, relationships, external_dependencies, and model_status",
            prompt,
        )
        self.assertNotIn("acknowledgement", prompt.lower())

    def test_freeform_preflight_prompt_remains_an_acknowledgement(self):
        prompt = runner.preflight_prompt("freeform_normalized")
        self.assertIn("Do not inspect the repository or use tools.", prompt)
        self.assertIn("acknowledgement", prompt.lower())

    def test_freeform_preflight_requires_successful_terminal_text(self):
        cases = [
            ({"info": {"finish": "stop", "error": "provider failed"}, "parts": [{"type": "text", "text": "ignored"}]}, "error"),
            ({"info": {}, "parts": [{"type": "text", "text": "not terminal"}]}, "terminal"),
            ({"info": {"finish": "error"}, "parts": [{"type": "text", "text": "failed"}]}, "terminal"),
            ({"info": {"finish": "tool-calls"}, "parts": [{"type": "text", "text": "intermediate"}]}, "terminal"),
            ({"info": {"finish": "stop"}, "parts": []}, "text"),
        ]
        for response, expected in cases:
            with self.subTest(expected=expected, response=response):
                error = runner.preflight_response_error(
                    "freeform_normalized",
                    response,
                    fixture_intact=True,
                )
                self.assertIsNotNone(error)
                self.assertIn(expected, error)

    def test_preflight_response_rejects_post_call_fixture_mutation(self):
        error = runner.preflight_response_error(
            "freeform_normalized",
            {"info": {"finish": "stop"}, "parts": [{"type": "text", "text": "ok"}]},
            fixture_intact=False,
        )
        self.assertIn("fixture", error)

    def test_freeze_input_proves_initial_copy_matches_source(self):
        with TemporaryDirectory() as temporary_directory:
            record = runner.freeze_input(Path(temporary_directory))
        self.assertTrue(record["initial_snapshot_match"])

    def test_prompt_attempt_is_recorded_before_http_failure(self):
        attempts = []
        with patch.object(
            runner,
            "_request",
            side_effect=[{"id": "session-1"}, RuntimeError("HTTP timeout")],
        ):
            with self.assertRaisesRegex(RuntimeError, "timeout"):
                runner._session_prompt(
                    "http://127.0.0.1:1",
                    "freeform_normalized",
                    "prompt",
                    1,
                    on_prompt_attempt=lambda: attempts.append("sent"),
                )
        self.assertEqual(attempts, ["sent"])

    def test_structured_session_request_uses_server_format_field(self):
        requests = []

        def observe_request(_base_url, method, path, payload, _timeout):
            if method == "POST" and path == "/session":
                return {"id": "session-1"}
            requests.append(payload)
            return {"info": {"finish": "stop", "structured_output": {"deployment_model": {}}}}

        with patch.object(runner, "_request", side_effect=observe_request):
            runner._session_prompt(
                "http://127.0.0.1:1",
                "structured_intermediate",
                "prompt",
                1,
            )

        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["format"], contract.structured_output_format())
        self.assertEqual(requests[0]["format"]["retryCount"], 1)
        self.assertNotIn("outputFormat", requests[0])

    def test_model_failure_status_is_propagated_to_semantic_score(self):
        score = contract.score_final_payload(
            "deployment_model: {}\n",
            "api-worker",
            status="MODEL_FAILURE",
        )
        self.assertEqual(score["status"], "MODEL_FAILURE")
        self.assertFalse(score["eligible_for_accuracy_scoring"])

    def test_primary_marks_schema_valid_semantic_regression_as_model_failure(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            args = argparse.Namespace(run_root=root, opencode="opencode", timeout=1)
            semantic_regression = {
                "status": "PASS",
                "eligible_for_accuracy_scoring": True,
                "exact_workload_set_match": False,
                "controller_type_accuracy": 0.0,
                "external_dependency_classification_accuracy": 0.0,
                "exact_external_dependency_set_match": False,
                "exact_relationship_set_match": False,
                "unsupported_deployment_claim_count": 1,
            }
            with (
                patch.object(runner, "RUNTIME_ROOT", root / "runtime"),
                patch.object(
                    runner,
                    "_fixture_integrity",
                    side_effect=[(True, {"phase": "before"}), (True, {"phase": "after"})],
                ),
                patch.object(runner, "_start_server", return_value=(None, "http://unused")),
                patch.object(
                    runner,
                    "_session_prompt",
                    return_value=(
                        {"parts": [{"type": "text", "text": "prompt"}]},
                        {
                            "info": {"finish": "stop"},
                            "parts": [{"type": "text", "text": "deployment_model: {}\n"}],
                        },
                    ),
                ),
                patch.object(runner, "validate_canonical_yaml", return_value=(True, "VALID")),
                patch.object(runner, "score_final_payload", return_value=semantic_regression),
            ):
                result = runner.run_primary("freeform_normalized", 1, root / "frozen", args)
            score_record = json.loads(
                (root / "freeform_normalized" / "repeat-01" / "semantic-score.json").read_text(encoding="utf-8")
            )
        self.assertEqual(result["status"], "MODEL_FAILURE")
        self.assertIn("semantic", result["reason"])
        self.assertEqual(score_record["status"], "MODEL_FAILURE")
        self.assertFalse(score_record["eligible_for_accuracy_scoring"])

    def test_rescore_saved_run_reclassifies_semantic_regressions_without_provider_calls(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            for condition in runner.CONDITIONS:
                preflight = root / "preflight" / condition
                preflight.mkdir(parents=True)
                (preflight / "result.json").write_text(
                    json.dumps({"condition": condition, "status": "PASS"}), encoding="utf-8"
                )
                for repeat in range(1, runner.REPEATS + 1):
                    output = root / condition / f"repeat-{repeat:02d}"
                    output.mkdir(parents=True)
                    (output / "final-output.yaml").write_text("deployment_model: {}\n", encoding="utf-8")
                    (output / "run.json").write_text(
                        json.dumps({"condition": condition, "repeat": repeat, "status": "PASS"}),
                        encoding="utf-8",
                    )

            def semantic_regression(*_args, **_kwargs):
                return {
                    "status": "PASS",
                    "eligible_for_accuracy_scoring": True,
                    "exact_workload_set_match": False,
                    "controller_type_accuracy": 0.0,
                    "exact_external_dependency_set_match": False,
                    "exact_relationship_set_match": False,
                    "unsupported_deployment_claim_count": 1,
                }

            with (
                patch.object(runner, "validate_canonical_yaml", return_value=(True, "VALID")),
                patch.object(runner, "score_final_payload", side_effect=semantic_regression),
            ):
                report = runner.rescore_saved_run(root)
            row = json.loads(
                (root / "structured_intermediate" / "repeat-01" / "run.json").read_text(encoding="utf-8")
            )
        self.assertEqual(report["classification"], "MODEL_FAILURE")
        self.assertEqual(report["scored_primary_trajectories"], 4)
        self.assertEqual(row["original_runtime_status"], "PASS")
        self.assertEqual(row["status"], "MODEL_FAILURE")

    def test_missing_provider_key_is_unavailable(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            runner.freeze_input(root)
            args = argparse.Namespace(run_root=root, opencode="opencode", timeout=1)
            with (
                patch.object(runner, "RUNTIME_ROOT", root / "runtime"),
                patch.object(runner.shutil, "which", return_value="opencode.exe"),
                patch.dict(os.environ, {"UPSTAGE_API_KEY": ""}),
            ):
                result = runner.preflight(
                    "freeform_normalized",
                    root / "frozen-input" / "fixture",
                    args,
                )
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_preflight_rechecks_fixture_after_session_call(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            runner.freeze_input(root)
            frozen = root / "frozen-input" / "fixture"
            args = argparse.Namespace(run_root=root, opencode="opencode", timeout=1)

            def mutate_then_respond(*_args, **_kwargs):
                (frozen / "app" / "api.py").write_text("mutated", encoding="utf-8")
                return (
                    {"parts": [{"type": "text", "text": "preflight"}]},
                    {"info": {"finish": "stop"}, "parts": [{"type": "text", "text": "ok"}]},
                )

            with (
                patch.object(runner, "RUNTIME_ROOT", root / "runtime"),
                patch.object(runner.shutil, "which", return_value="opencode.exe"),
                patch.object(runner, "_start_server", return_value=(None, "http://unused")),
                patch.object(runner, "_session_prompt", side_effect=mutate_then_respond),
                patch.dict(os.environ, {"UPSTAGE_API_KEY": "present"}),
            ):
                result = runner.preflight("freeform_normalized", frozen, args)
        self.assertEqual(result["status"], "HARNESS_FAILURE")
        self.assertFalse(result["checks"]["fixture_integrity_after_response"])

    def test_primary_integrity_failure_updates_run_and_score_statuses(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            args = argparse.Namespace(run_root=root, opencode="opencode", timeout=1)
            with (
                patch.object(runner, "RUNTIME_ROOT", root / "runtime"),
                patch.object(
                    runner,
                    "_fixture_integrity",
                    side_effect=[(True, {"phase": "before"}), (False, {"phase": "after"})],
                ),
                patch.object(runner, "_start_server", return_value=(None, "http://unused")),
                patch.object(
                    runner,
                    "_session_prompt",
                    return_value=(
                        {"parts": [{"type": "text", "text": "prompt"}]},
                        {
                            "info": {"finish": "stop"},
                            "parts": [{"type": "text", "text": "deployment_model: {}\n"}],
                        },
                    ),
                ),
                patch.object(runner, "validate_canonical_yaml", return_value=(True, "VALID")),
                patch.object(
                    runner,
                    "score_final_payload",
                    return_value={"status": "PASS", "eligible_for_accuracy_scoring": True},
                ),
            ):
                result = runner.run_primary("freeform_normalized", 1, root / "frozen", args)
            run_record = json.loads(
                (root / "freeform_normalized" / "repeat-01" / "run.json").read_text(encoding="utf-8")
            )
            score_record = json.loads(
                (root / "freeform_normalized" / "repeat-01" / "semantic-score.json").read_text(encoding="utf-8")
            )
        self.assertEqual(result["status"], "HARNESS_FAILURE")
        self.assertEqual(run_record["status"], "HARNESS_FAILURE")
        self.assertEqual(score_record["status"], "HARNESS_FAILURE")


if __name__ == "__main__":
    unittest.main()
