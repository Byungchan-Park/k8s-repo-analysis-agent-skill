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


if __name__ == "__main__":
    unittest.main()
