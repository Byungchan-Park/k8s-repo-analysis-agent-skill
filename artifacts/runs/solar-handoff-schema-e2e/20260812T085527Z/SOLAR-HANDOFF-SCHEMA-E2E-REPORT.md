# Solar Handoff schema E2E verification

## Classification

`HANDOFF_RESPONSE_PARTIALLY_VALID`

## Scope and preflight

This is one host-context `upstage/solar-pro2` trajectory against repo-04 with
the new deterministic handoff evidence and a JSON-only Handoff v0.1 response
contract. A fresh isolated-runtime preflight passed input readiness, terminal
response, provider credential, evidence availability, and snapshot integrity
before the scored run began.

## Contract result

The response completed in 87.7 seconds, used no tools, left the snapshot
unchanged, and was raw JSON with no trailing prose. It passed the requested
machine checks:

- exact top-level key set and schema version;
- workload presence and required major sections;
- runtime context key presence;
- derived controller rationale plus evidence list; and
- relationship field presence.

## Material result

The response is structurally consumable but not yet semantically suitable as a
canonical deployment handoff:

- It promoted image-only `redis` and `flower` to Deployments and left
  `external_dependencies` empty. This repeats the known Flower ownership
  failure and adds Redis ownership overreach.
- Relationship targets are labelled `Deployment`, rather than identifying
  Redis as an external dependency.
- Several nested sections use a generic `{layer,status,value,evidence}`
  wrapper instead of the canonical v0.1 shapes: `identity` lacks its layer and
  provenance wrapper; `lifecycle` lacks `mode`; `network` lacks `inbound` and
  `service_decision`; and `configuration`, `state`, and `health` lack their
  normalized candidate/observation subfields.

Accordingly, this single run validates that Solar can return clean JSON and
surface runtime/configuration/unknown context, but it does **not** validate
semantic ownership or full canonical-IR conformance. No prompt tuning or
additional trajectory was run.

## Evidence

- Preflight: `preflight-summary.json`
- Run: `run-summary.json`, `repo-04/repeat-01/run.json`
- Machine validation: `repo-04/repeat-01/structural-validation.json`
- Raw response: `repo-04/repeat-01/model-output.txt`
