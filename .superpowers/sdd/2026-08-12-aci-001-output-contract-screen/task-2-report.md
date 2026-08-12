# Task 2 report: structured intermediate rendering and canonical validation

## Files changed

- `scripts/aci_001_output_contract.py`
  - adds the OpenCode JSON transport schema with `retryCount: 0`;
  - renders returned structured objects deterministically with `yaml.safe_dump`;
  - validates temporary candidate YAML through the existing canonical validator;
  - adapts `score_ablation.score` for a single payload and frozen fixture.
- `scripts/test_aci_001_output_contract.py`
  - covers transport schema fields, YAML rendering, unaltered validator diagnostics,
    and alias-aware frozen-fixture scoring.

## RED evidence

`python -m unittest scripts.test_aci_001_output_contract -v` failed as expected
before implementation: the four new contract calls raised `AttributeError` because
the structured schema, renderer, validator adapter, and scorer adapter were absent.
The six pre-existing normalization tests passed.

## GREEN evidence

The focused suite was rerun outside the managed sandbox because its Python file
creation hook hangs temporary-directory operations. Host execution completed with:

```
Ran 10 tests in 0.484s
OK
```

## Self-review

- The transport schema exposes exactly the six canonical top-level deployment-model
  fields and sets `retryCount` to zero.
- YAML is serialized locally, with no Markdown fence or model YAML request.
- Validation uses only a disposable candidate path under `artifacts`; fixtures are
  not written.
- Scoring delegates to `score_ablation.score`, retaining its YAML parser, aliases,
  and frozen `evals/ground-truth/<fixture>.json` lookup.
- No runner or production `SKILL.md` was changed.

## Commit

`feat: add structured intermediate output contract` (the final amended Task 2 commit)
