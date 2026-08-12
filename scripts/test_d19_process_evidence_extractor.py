"""Focused regression tests for the D19 generic process-evidence extension."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_d15_spring_petclinic_probe as extractor  # noqa: E402


def evidence(name: str) -> list[dict]:
    return extractor.structured_evidence_for(ROOT / "artifacts" / "d19snapshots" / name)


def values(facts: list[dict], kind: str) -> list[dict]:
    return [fact["value"] for fact in facts if fact["kind"] == kind and isinstance(fact["value"], dict)]


class D19ProcessEvidenceTests(unittest.TestCase):
    def test_repo_01_is_semantically_identical_to_frozen_d15_evidence(self) -> None:
        frozen = json.loads((ROOT / "artifacts" / "runs" / "d19-evidence-based-real-repository-topology-generalization-probe" / "20260812T052657Z" / "frozen-evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence("repo-01"), frozen["repo-01"])

    def test_repo_02_compose_dockerfile_and_uvicorn_chain(self) -> None:
        facts = evidence("repo-02")
        self.assertIn({"service": "app", "build_context": ".", "dockerfile": "Dockerfile"}, values(facts, "compose_service_runtime_definition"))
        self.assertTrue(any(value["dockerfile"] == "Dockerfile" and value["instruction"] == "CMD" for value in values(facts, "dockerfile_runtime_command")))
        self.assertTrue(any(value["target"] == "app.main:app" for value in values(facts, "executable_target")))
        self.assertIn({"service": "db", "image": "postgres:11.5-alpine"}, values(facts, "compose_service_descriptor"))

    def test_repo_03_keeps_each_compose_dockerfile_chain_separate(self) -> None:
        facts = evidence("repo-03")
        links = values(facts, "compose_service_runtime_definition")
        expected = {
            ("recommender", "./recommender-service", "recommender-service/Dockerfile"),
            ("fraud_detection", "./fraud_detection_service", "fraud_detection_service/Dockerfile"),
            ("chatbot", "./chatbot_service", "chatbot_service/Dockerfile"),
        }
        self.assertEqual({(item["service"], item["build_context"], item["dockerfile"]) for item in links}, expected)
        commands = values(facts, "dockerfile_runtime_command")
        targets = values(facts, "executable_target")
        for _, _, dockerfile in expected:
            self.assertTrue(any(value["dockerfile"] == dockerfile and value["instruction"] == "CMD" for value in commands))
            self.assertTrue(any(fact["sources"] == [dockerfile] and fact["value"]["target"] == "main:app" for fact in facts if fact["kind"] == "executable_target"))

    def test_repo_04_exposes_api_worker_and_image_command_facts(self) -> None:
        facts = evidence("repo-04")
        links = values(facts, "compose_service_runtime_definition")
        self.assertIn({"service": "fastapi", "build_context": ".", "dockerfile": "Dockerfile"}, links)
        self.assertIn({"service": "worker", "build_context": "./celery_app/", "dockerfile": "celery_app/Dockerfile"}, links)
        self.assertTrue(any(value.get("target") == "main:app" for value in values(facts, "executable_target")))
        self.assertTrue(any(value.get("target") == "celery_app" for value in values(facts, "executable_target")))
        descriptors = values(facts, "compose_service_descriptor")
        self.assertIn({"service": "redis", "image": "redis:6.0"}, descriptors)
        self.assertIn({"service": "flower", "image": "mher/flower:0.9.7", "command": ["--broker=redis://redis:6379/0"]}, descriptors)

    def test_facts_do_not_add_answer_bearing_fields(self) -> None:
        forbidden = {"is_workload", "independent_lifecycle", "deployable", "controller", "microservice", "monolith"}
        for repository in ("repo-01", "repo-02", "repo-03", "repo-04"):
            for fact in evidence(repository):
                self.assertFalse(forbidden & set(fact))
                self.assertFalse(forbidden & set(fact["value"]) if isinstance(fact["value"], dict) else False)


if __name__ == "__main__":
    unittest.main()
