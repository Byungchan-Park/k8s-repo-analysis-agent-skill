import unittest

from scripts import aci_001_output_contract as contract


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


if __name__ == "__main__":
    unittest.main()
