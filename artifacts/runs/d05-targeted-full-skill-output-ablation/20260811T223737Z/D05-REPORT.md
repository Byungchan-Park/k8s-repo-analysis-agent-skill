# D05 — Targeted Full-Skill Output Ablation

Fixture: `single-java-monolith` only. Model/runtime: Solar Pro 3 via the same
OpenCode PTY procedure, tools, and 300-second timeout used for D04. Every run
used D04's unchanged three-field diagnostic YAML contract. The fixture stayed
unchanged for every eligible run.

## Baseline used for comparison

D04's Full condition completed 2/3 responses, but parsed 0/3. Its workload
and controller metrics were therefore 0/3. The original Full output contained
either a fenced canonical-style response or prose rather than the shared
diagnostic document.

## Eligible D05 variants

| Variant | Exact Full block removed | Completion | Parseable | Workload set | Controller | Prose violations | Extra-field violations |
|---|---|---:|---:|---:|---:|---:|---:|
| `full-minus-output-template` | The `### 6. Render output` instruction and the `## Output` instruction, both directing use of `assets/deployment-model-template.yaml` / Deployment Model YAML | 2/3 | 1/3 | 1/3 | 1/3 | 2/3 | 0/3 |
| `full-minus-workflow-finalization` | The nine-item internal `## Workflow` checklist | 3/3 | 3/3 | 3/3 | 1/3 | 0/3 | 0/3 |

The initial D05 launcher directory (`20260811T222901Z`) is excluded: its three
attempts failed before OpenCode started because a Windows private ACL on the
temporary runtime prevented creation of `opencode.json`. It has zero model
calls and is not evidence about any variant. The clean run is this directory.

## Exact block that restored parseability

The following 12-line Full-Skill block was removed, and no other Full-Skill
text or domain reference was changed:

```markdown
Track this checklist internally and do not skip a decision because a later field is easy to infer.

- [ ] 1. Survey high-signal files.
- [ ] 2. Enumerate production executable-process candidates.
- [ ] 3. Accept/reject each candidate as a production process.
- [ ] 4. Decide workload boundaries.
- [ ] 5. Classify workload type for each accepted unit.
- [ ] 6. Gather only fields required by the Deployment Model.
- [ ] 7. Model workload relationships and external dependencies.
- [ ] 8. Render the canonical Deployment Model.
- [ ] 9. Validate and repair before returning.
```

Its recorded SHA-256 is
`bb24317f157871c786d5c28fa36dbeb0d890fe32f77e7ddd1c332384ed9f1c2b`.

## Interpretation

The workflow/finalization checklist is the strongest causal candidate for the
Full-Skill/D04 output-contract conflict. Removing it changed parseability from
D04 Full's 0/3 to 3/3 while preserving correct workload boundaries in all three
runs. The output/template-only ablation helped only once and did not meet the
reliability stop condition.

The evidence supports redesigning, not simply deleting, the checklist in the
production Skill. In particular, the canonical-render and validator/repair
steps should be made conditional on the active requested output contract and
kept separate from the boundary-discovery workflow. This targeted result does
not isolate the individual checklist line responsible, and controller accuracy
remained only 1/3 (`unknown`, `unknown`, `Deployment`), so it is not evidence
to remove semantic boundary guidance or to claim full diagnostic correctness.
