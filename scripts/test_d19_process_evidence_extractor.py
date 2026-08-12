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
    def test_repo_01_links_parent_module_artifact_and_bootstrap_ownership(self) -> None:
        facts = evidence("repo-01")
        self.assertIn(
            {
                "parent_manifest": "pom.xml",
                "module_path": "application",
                "child_manifest": "application/pom.xml",
            },
            values(facts, "maven_declared_module"),
        )
        self.assertIn(
            {
                "module_manifest": "application/pom.xml",
                "artifact_id": "application",
            },
            values(facts, "maven_module_artifact"),
        )
        self.assertIn(
            {
                "module_manifest": "application/pom.xml",
                "effective_packaging": "jar",
                "packaging_origin": "maven_default",
            },
            values(facts, "maven_module_output"),
        )
        self.assertIn(
            {
                "bootstrap": "com.example.multimodule.application.DemoApplication",
                "source_path": "application/src/main/java/com/example/multimodule/application/DemoApplication.java",
                "owning_module_manifest": "application/pom.xml",
                "artifact_id": "application",
            },
            values(facts, "executable_bootstrap_ownership"),
        )
        artifacts = values(facts, "maven_module_artifact")
        self.assertIn({"module_manifest": "pom.xml", "artifact_id": "gs-multi-module"}, artifacts)
        self.assertNotEqual(
            next(item["artifact_id"] for item in artifacts if item["module_manifest"] == "pom.xml"),
            next(item["artifact_id"] for item in artifacts if item["module_manifest"] == "application/pom.xml"),
        )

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

    def test_repo_04_exposes_api_worker_image_and_documented_command_facts(self) -> None:
        facts = evidence("repo-04")
        links = values(facts, "compose_service_runtime_definition")
        self.assertIn({"service": "fastapi", "build_context": ".", "dockerfile": "Dockerfile"}, links)
        self.assertIn({"service": "worker", "build_context": "./celery_app/", "dockerfile": "celery_app/Dockerfile"}, links)
        self.assertTrue(any(value.get("target") == "main:app" for value in values(facts, "executable_target")))
        self.assertFalse(any(value.get("target") in {"celery_app", "main.celery_app"} for value in values(facts, "executable_target")))
        references = values(facts, "command_application_reference")
        self.assertIn(
            {
                "launcher": "celery",
                "option": "-A",
                "reference_type": "python_module",
                "reference": "celery_app",
                "command": "celery -A celery_app worker --loglevel=info",
                "origin": "documented_runtime_command",
            },
            references,
        )
        self.assertIn(
            {
                "launcher": "celery",
                "option": "-A",
                "reference_type": "python_module",
                "reference": "main.celery_app",
                "command": "celery -A main.celery_app flower",
                "origin": "documented_runtime_command",
            },
            references,
        )
        descriptors = values(facts, "compose_service_descriptor")
        self.assertIn({"service": "redis", "image": "redis:6.0"}, descriptors)
        self.assertIn({"service": "flower", "image": "mher/flower:0.9.7", "command": ["--broker=redis://redis:6379/0"]}, descriptors)
        provenance = values(facts, "compose_build_provenance")
        self.assertIn(
            {
                "service": "fastapi",
                "repository_local_build_context_present": True,
                "build_context": ".",
                "repository_local_dockerfile_binding_present": True,
                "dockerfile": "Dockerfile",
                "image_reference_present": False,
            },
            provenance,
        )
        self.assertIn(
            {
                "service": "worker",
                "repository_local_build_context_present": True,
                "build_context": "./celery_app/",
                "repository_local_dockerfile_binding_present": True,
                "dockerfile": "celery_app/Dockerfile",
                "image_reference_present": False,
            },
            provenance,
        )
        for service, image in (("redis", "redis:6.0"), ("flower", "mher/flower:0.9.7")):
            self.assertIn(
                {
                    "service": service,
                    "repository_local_build_context_present": False,
                    "repository_local_dockerfile_binding_present": False,
                    "image_reference_present": True,
                    "image_reference": image,
                },
                provenance,
            )

    def test_facts_do_not_add_answer_bearing_fields(self) -> None:
        forbidden = {
            "is_workload", "not_workload", "repository_owned_workload",
            "independently_deployable", "independent_lifecycle", "deployable",
            "controller", "microservice", "monolith",
        }
        for repository in ("repo-01", "repo-02", "repo-03", "repo-04"):
            for fact in evidence(repository):
                self.assertFalse(forbidden & set(fact))
                self.assertFalse(forbidden & set(fact["value"]) if isinstance(fact["value"], dict) else False)

    def test_compose_runtime_context_preserves_network_config_state_and_endpoint_provenance(self) -> None:
        repo02 = evidence("repo-02")
        self.assertIn(
            {"service": "app", "host_port": "8000", "container_port": "8000", "protocol": "tcp"},
            values(repo02, "compose_network_binding"),
        )
        self.assertIn(
            {
                "service": "app",
                "name": "DATABASE_URL",
                "value_classification": "secret_candidate",
                "endpoint": "postgresql://db/postgres",
            },
            values(repo02, "compose_environment"),
        )
        self.assertIn(
            {"source": "app", "target": "db", "relationship_type": "startup_order"},
            values(repo02, "compose_dependency"),
        )
        self.assertIn(
            {"service": "db", "source": "./postgres-data", "target": "/var/lib/postgresql/data", "mode": "cached"},
            values(repo02, "compose_volume_mount"),
        )
        self.assertIn({"dockerfile": "Dockerfile", "port": "8000", "protocol": "tcp"}, values(repo02, "dockerfile_exposed_port"))
        repo04 = evidence("repo-04")
        self.assertIn(
            {"endpoint": "redis://redis:6379/0", "scheme": "redis", "origin": "compose_command"},
            values(repo04, "endpoint_reference"),
        )


if __name__ == "__main__":
    unittest.main()
