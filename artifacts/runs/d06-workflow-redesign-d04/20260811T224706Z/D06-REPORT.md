# D06 — Production Workflow Contract Redesign

Status: **NOT VALIDATED**. The required D04 Full reliability threshold was not
met, so the normal canonical Deployment Model probe was not run and no further
Skill changes were made.

## Production change

`SKILL.md` was changed only in the workflow/finalization area:

- replaced the nine-step checklist with four output-format-agnostic analysis
  steps: evidence survey/candidate acceptance, boundary/type decisions,
  relationships/dependencies, and an evidence-completeness stop rule;
- renamed the deployment-evidence section so its fields are required by the
  active request rather than unconditionally by a Deployment Model;
- merged output and validation directions into one policy that says to follow
  the active request/runtime contract, use the canonical template only when a
  Deployment Model is requested without a narrower override, and run the
  canonical validator only for the canonical contract;
- removed the duplicate unconditional `## Output` instruction.

Workload-boundary rules, gotchas, evidence states, exploration guidance, and
semantic evidence checks were not changed.

## Required D04 verification

Fixture: `single-java-monolith`; condition: Full only; model/runtime/tools:
Solar Pro 3 through the D04 OpenCode PTY harness; timeout: 300 seconds;
diagnostic contract: unchanged from D04. All runs left the fixture unchanged.

| Full result | Completion | Parseable | Correct workload set | Controller correct |
|---|---:|---:|---:|---:|
| Pre-D06 D04 | 2/3 | 0/3 | 0/3 | 0/3 |
| Post-D06 D04 | 2/3 | 1/3 | 1/3 | 1/3 |
| Required threshold | 3/3 | 3/3 | 3/3 | — |

Post-D06 details:

1. Repeat 1 timed out at 300 seconds after one observed read call.
2. Repeat 2 returned valid diagnostic YAML with workload `OrdersApp` and
   controller `Deployment`; the scorer canonicalized the workload to `orders`.
3. Repeat 3 returned the diagnostic fields inside a fenced `yaml` block; YAML
   parsing therefore failed before workload scoring.

The result is an improvement over D04 Full, but not reliable. It cannot be
classified `WORKFLOW_REDESIGN_VALIDATED`.

## Stop decision

The normal canonical Deployment Model contract was deliberately not run. The
D06 instruction requires reporting and stopping when either required probe is
not reliable; continuing would not make this redesign validated.

## Harness note

The D04 harness was minimally adjusted to create its short disposable runtime
with inherited workspace ACLs. In this managed Windows environment,
`tempfile.mkdtemp` gave OpenCode a private directory it could not reopen. The
prompt, model, tool permissions, fixture, response collection, and timeout
are unchanged by that harness fix.
