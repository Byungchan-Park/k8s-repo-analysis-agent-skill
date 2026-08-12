# D07 — Residual Workflow Regression

Status: **residual causal candidate identified**. Production `SKILL.md` was
not changed during D07.

## Scope and method

All runs used `single-java-monolith`, the unchanged D04 tiny diagnostic
contract, Solar Pro 3, the same Full OpenCode PTY runtime/tool permissions, and
a 300-second timeout. The compared fixture was unchanged in every completed
trajectory.

Metrics distinguish raw response compliance from semantic YAML recovery:

- **Raw parseable**: YAML parses as returned.
- **Exact contract adherence**: raw YAML has exactly the three requested
  diagnostic fields and their required shape; a Markdown fence violates this.
- **Semantic parseable / workload set**: the same score after stripping only a
  single document-wrapping `yaml`/`yml` fence. Prose or extra content is never
  stripped.
- **Timeout/noncompletion**: no terminal assistant response before 300 seconds.

## Comparison

| Condition | Raw parseable | Exact adherence | Semantic parseable | Semantic workload set | Timeout/noncompletion |
|---|---:|---:|---:|---:|---:|
| D05 workflow removed | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 |
| D06 redesigned Full | 1/3 | 1/3 | 2/3 | 2/3 | 1/3 |
| D06 minus analysis-workflow block | 2/3 | 2/3 | 3/3 | 1/3 | 0/3 |
| D06 minus validation/repair-policy line | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 |

The D06 Full fenced response is semantically valid after the harmless fence is
removed, so it counts toward semantic YAML/workload correctness but remains an
exact-output-contract violation. The analysis-workflow ablation's semantic
figures were recalculated from its retained raw outputs after correcting the
fence matcher; its first machine summary predates that scorer-only correction.

## Exact residual candidate

Removing only this D06-added line restored all required diagnostic properties
in all three repetitions:

```markdown
- Validate and repair against the active output contract. Run `python scripts/validate_deployment_model.py <output.yaml>` only for the canonical Deployment Model; do not apply its schema or repair loop to a narrower or different contract.
```

This is the strongest residual causal candidate. It repeats `validate` and
`repair` in a request that explicitly says not to run a validator or repair
loop. Its conditional wording did not reliably prevent the conflicting
finalization concept from influencing Solar Pro 3. In contrast, removing the
reintroduced output-agnostic analysis workflow did not restore the D05 result.

## Stop decision

D07 stops here. The one-line policy removal reliably explains the observed
regression on this targeted probe. No production change, canonical Deployment
Model probe, JPetStore run, or broader matrix was performed.
