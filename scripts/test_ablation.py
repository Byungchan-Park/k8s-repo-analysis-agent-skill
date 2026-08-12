#!/usr/bin/env python3
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import score_ablation


class AblationTests(unittest.TestCase):
    def test_ground_truth_has_required_fields(self):
        required = {"expected_workloads", "must_not_be_workloads", "external_dependencies", "expected_relationships", "forbidden_inferences", "intentionally_unknown"}
        paths = list((ROOT / "evals" / "ground-truth").glob("*.json"))
        self.assertGreaterEqual(len(paths), 6)
        for path in paths:
            self.assertTrue(required <= json.loads(path.read_text(encoding="utf-8")).keys(), path.name)

    def test_normalizes_order_but_not_boundaries(self):
        lookup = {"api": "api", "worker": "worker"}
        model = {"workload_units": [{"id": "worker"}, {"id": "api"}]}
        actual, _, _ = score_ablation.output_workloads(model, lookup)
        self.assertEqual(actual, {"api", "worker"})
        self.assertNotEqual(actual, {"api"})

    def test_minimal_skill_is_materially_smaller(self):
        minimal = (ROOT / "evals" / "minimal-skill" / "SKILL.md").read_text(encoding="utf-8")
        full = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertLess(len(minimal.encode()), len(full.encode()))

    def test_validates_canonical_model(self):
        text = "deployment_model:\n  application: {name: x}\n  process_candidates: []\n  workload_units: []\n  relationships: []\n  external_dependencies: []\n  model_status: complete\n"
        model, error = score_ablation.load_model(text)
        self.assertIsNone(error)
        self.assertEqual(model["application"]["name"], "x")

    def test_conditions_share_the_same_output_contract(self):
        prompts = [__import__("run_ablation").prompt_for(condition) for condition in ("baseline", "minimal", "full")]
        contracts = [prompt[prompt.index("Return YAML only."):] for prompt in prompts]
        self.assertEqual(contracts[0], contracts[1])
        self.assertEqual(contracts[1], contracts[2])


if __name__ == "__main__": unittest.main()
