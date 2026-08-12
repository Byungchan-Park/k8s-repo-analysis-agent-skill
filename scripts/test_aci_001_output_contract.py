import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import aci_001_output_contract as contract
from scripts import run_aci_001_output_contract_screen as runner


class NormalizeFreeformYamlTests(unittest.TestCase):
    def test_normalize_accepts_valid_yaml_without_rewriting(self):
        raw = "deployment_model:\n  application: {name: api}\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertEqual(payload, raw)
        self.assertEqual(rule, "RAW_VALID_YAML")
        self.assertIsNone(error)

    def test_normalize_removes_one_complete_outer_yaml_fence(self):
        raw = "```yaml\ndeployment_model:\n  application: {name: api}\n```\n"
        payload, rule, error = contract.normalize_freeform_yaml(raw)
        self.assertEqual(payload, "deployment_model:\n  application: {name: api}\n")
        self.assertEqual(rule, "SINGLE_OUTER_YAML_FENCE")
        self.assertIsNone(error)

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
        self.assertEqual(output_format["retryCount"], 0)
        required = output_format["schema"]["properties"]["deployment_model"]["required"]
        self.assertEqual(required, ["application", "process_candidates", "workload_units", "relationships", "external_dependencies", "model_status"])

    def test_structured_intermediate_is_rendered_as_plain_yaml(self):
        payload = contract.render_structured_intermediate({"deployment_model": {"application": {"name": "api"}}})
        self.assertTrue(payload.startswith("deployment_model:\n"))
        self.assertNotIn("```", payload)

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
            "  external_dependencies: [redis]\n",
            "api-worker",
        )
        self.assertTrue(score["eligible_for_accuracy_scoring"])
        self.assertTrue(score["exact_workload_set_match"])


class OutputContractScreenTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
