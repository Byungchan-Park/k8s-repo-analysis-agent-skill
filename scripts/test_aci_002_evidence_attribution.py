"""ACI-002 deterministic tests for ownership-safe handoff evidence attribution."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import handoff_model  # noqa: E402
import run_d15_spring_petclinic_probe as extractor  # noqa: E402


def _deployment(reason: str, *sources: str) -> dict[str, object]:
    return {
        "recommendation": "Deployment",
        "confidence": "medium",
        "rationale": reason,
        "evidence_sources": list(sources),
    }


class ACI002EvidenceAttributionTests(unittest.TestCase):
    def test_root_context_sibling_processes_do_not_share_command_environment_or_network(self) -> None:
        facts = extractor.structured_evidence_for(ROOT / "fixtures" / "api-worker")
        handoff = handoff_model.build_handoff(
            "api-worker",
            facts,
            [
                {
                    "id": "api",
                    "identity": {"compose_service": "api"},
                    "lifecycle": "long_running",
                    "controller": _deployment("API process has its own Compose service command.", "docker-compose.yml"),
                },
                {
                    "id": "worker",
                    "identity": {"compose_service": "worker"},
                    "lifecycle": "long_running",
                    "controller": _deployment("Worker process has its own Compose service command.", "docker-compose.yml"),
                },
            ],
        )

        workloads = {item["id"]: item for item in handoff["workloads"]}
        self.assertEqual(workloads["api"]["runtime"]["command"]["value"], "python -m app.api")
        self.assertEqual(workloads["worker"]["runtime"]["command"]["value"], "python -m app.worker")
        self.assertEqual(
            [item["value"]["service"] for item in workloads["api"]["network"]["inbound"]],
            ["api"],
        )
        self.assertEqual(workloads["worker"]["network"]["inbound"], [])
        self.assertEqual(workloads["api"]["configuration"]["environment"], [])
        self.assertEqual(workloads["worker"]["configuration"]["environment"], [])
        relationship_sources = {(item["source"], item["target"]["id"]) for item in handoff["relationships"]}
        self.assertNotIn(("api", "redis"), relationship_sources)
        self.assertIn(("worker", "redis"), relationship_sources)

    def test_image_only_first_party_service_is_unknown_not_external_when_marked_repository_owned(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            target = Path(temporary_directory)
            (target / "docker-compose.yml").write_text(
                "services:\n"
                "  api:\n"
                "    image: ghcr.io/example/internal-api:1.0\n"
                "    ports: ['8080:8080']\n",
                encoding="utf-8",
            )
            facts = extractor.structured_evidence_for(target)
            facts.append(
                extractor.fact(
                    "repository_service_ownership",
                    {"service": "api", "ownership": "repository_owned", "reason": "declared by external inventory"},
                    "inventory.json",
                )
            )
            handoff = handoff_model.build_handoff(
                "image-only-first-party",
                facts,
                [
                    {
                        "id": "api",
                        "identity": {"compose_service": "api"},
                        "lifecycle": "long_running",
                        "controller": _deployment("Image-only service is in scope but lacks local build context.", "docker-compose.yml"),
                    }
                ],
            )
        self.assertEqual(handoff["external_dependencies"], [])
        workload = handoff["workloads"][0]
        self.assertEqual(workload["runtime"]["image"]["value"], "ghcr.io/example/internal-api:1.0")
        self.assertEqual(workload["runtime"]["build_context"]["status"], "unknown")
        self.assertEqual(workload["runtime"]["ownership"]["status"], "ambiguous")
        self.assertIn("no repository-local build context", workload["runtime"]["ownership"]["reason"])


if __name__ == "__main__":
    unittest.main()
