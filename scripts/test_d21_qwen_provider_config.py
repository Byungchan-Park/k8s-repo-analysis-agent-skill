import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_d21_r_topology_regression as runner


class QwenProviderConfigTest(unittest.TestCase):
    def test_openai_compatible_config_uses_requested_qwen_endpoint(self):
        args = argparse.Namespace(
            provider="local-qwen",
            model="qwen-35b-a3b",
            base_url="http://172.16.4.239:3000/v1",
            api_key_env="QWEN_DUMMY_API_KEY",
        )

        config = runner.provider_config(args)

        self.assertEqual(config["model"], "local-qwen/qwen-35b-a3b")
        self.assertEqual(config["provider"]["local-qwen"]["npm"], "@ai-sdk/openai-compatible")
        self.assertEqual(config["provider"]["local-qwen"]["options"]["baseURL"], "http://172.16.4.239:3000/v1")
        self.assertEqual(config["provider"]["local-qwen"]["options"]["apiKey"], "{env:QWEN_DUMMY_API_KEY}")


if __name__ == "__main__":
    unittest.main()
