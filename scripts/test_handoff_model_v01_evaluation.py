"""Tests for the deterministic v0.1 handoff sufficiency assessment."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_handoff_model_v01_evaluation as evaluation  # noqa: E402


class HandoffModelEvaluationTests(unittest.TestCase):
    def test_all_frozen_repositories_receive_examples_and_manifest_context_coverage(self) -> None:
        result = evaluation.evaluate(ROOT / "artifacts" / "d19snapshots")
        self.assertEqual(set(result["examples"]), {"repo-01", "repo-02", "repo-03", "repo-04"})
        categories = {"runtime", "relationships", "network", "config_secrets", "state", "health", "controller_context", "engineer_followup"}
        for row in result["sufficiency"]:
            self.assertEqual(set(row["categories"]), categories)
            self.assertTrue(set(row["categories"].values()) <= {"available", "partially_available", "unavailable_from_repository", "extractor_gap"})
        self.assertEqual(result["classification"], "HANDOFF_MODEL_V0_1_READY")


if __name__ == "__main__":
    unittest.main()
