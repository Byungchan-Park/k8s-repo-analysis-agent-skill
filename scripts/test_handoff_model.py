"""Contract tests for Kubernetes Deployment Handoff Model v0.1."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import handoff_model  # noqa: E402
import run_d15_spring_petclinic_probe as extractor  # noqa: E402


class HandoffModelTests(unittest.TestCase):
    def test_build_handoff_keeps_derived_controller_and_redis_relationship_traceable(self) -> None:
        facts = extractor.structured_evidence_for(ROOT / "artifacts" / "d19snapshots" / "repo-04")
        handoff = handoff_model.build_handoff(
            "repo-04",
            facts,
            [{
                "id": "worker",
                "identity": {"compose_service": "worker"},
                "controller": {
                    "recommendation": "Deployment",
                    "confidence": "medium",
                    "rationale": "The repository-local worker has a container start definition and no finite or scheduled signal.",
                    "evidence_sources": ["docker-compose.yml", "celery_app/Dockerfile"],
                },
            }],
        )
        worker = handoff["workloads"][0]
        self.assertEqual(worker["controller"]["layer"], "derived")
        self.assertEqual(worker["controller"]["recommendation"], "Deployment")
        self.assertEqual(worker["runtime"]["command"]["status"], "observed")
        self.assertTrue(worker["controller"]["evidence"])
        redis = next(item for item in handoff["relationships"] if item["target"]["id"] == "redis" and item["protocol"] == "redis")
        self.assertEqual(redis["source"], "worker")
        self.assertEqual(redis["target"]["kind"], "external_dependency")
        self.assertEqual(redis["protocol"], "redis")
        self.assertTrue(redis["evidence"])
        self.assertEqual(handoff_model.validate_handoff(handoff), [])

    def test_missing_runtime_and_deployment_values_are_explicitly_unresolved(self) -> None:
        handoff = handoff_model.build_handoff(
            "empty",
            [],
            [{
                "id": "unknown-process",
                "identity": {"logical_name": "unknown-process"},
                "controller": {
                    "recommendation": "unknown",
                    "confidence": "low",
                    "rationale": "No lifecycle evidence was supplied.",
                    "evidence_sources": [],
                },
            }],
        )
        workload = handoff["workloads"][0]
        self.assertEqual(workload["runtime"]["command"]["status"], "unknown")
        self.assertIn("replica count", handoff["engineer_input_required"])
        self.assertIn("production image reference", workload["unresolved"])

    def test_literal_endpoint_without_repository_service_is_retained_as_external_dependency(self) -> None:
        facts = extractor.structured_evidence_for(ROOT / "artifacts" / "d19snapshots" / "repo-03")
        handoff = handoff_model.build_handoff(
            "repo-03",
            facts,
            [{
                "id": "recommender",
                "identity": {"compose_service": "recommender"},
                "controller": {"recommendation": "Deployment", "confidence": "medium", "rationale": "Current lifecycle reasoning.", "evidence_sources": ["docker-compose.yml"]},
            }],
        )
        self.assertIn("huggingface.co", {item["id"] for item in handoff["external_dependencies"]})


if __name__ == "__main__":
    unittest.main()
