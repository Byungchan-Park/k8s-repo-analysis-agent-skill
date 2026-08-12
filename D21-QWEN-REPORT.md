# D21-Qwen — Fixed-Repeat Topology Regression Preflight

## Classification

`HARNESS_FAILURE`

The Qwen OpenAI-compatible runtime reached OpenCode input-ready state, but did
not persist the required no-repository-inspection terminal acknowledgement
within the 60-second host preflight window. No scored model trajectory was
started or aggregated.

## Configuration

- Endpoint: `http://172.16.4.249:3000/v1`
- Configured provider/model: `local-qwen/qwen-35b-a3b`
- API key mode: isolated `QWEN_DUMMY_API_KEY=dummy`

## Gates

- D21-F frozen evidence, source paths, conclusion-leakage scan, snapshot
  hashes, ground truth, and both unchanged criteria: pass.
- OpenCode executable, provider key, and input readiness: pass.
- Terminal response: fail.
- Scored runs: `0/8`.

The endpoint `/v1/models` request also failed to connect from the host, so the
configured model ID could not be confirmed or replaced from a server catalog.
No production Skill, extractor, criteria, snapshots, or ground truth changed.
