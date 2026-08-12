# Kubernetes Deployment Handoff Model v0.1 Design

## Goal

Produce a machine-readable, evidence-grounded handoff that lets a Kubernetes
engineer draft a first manifest set without rediscovering repository runtime
facts. The handoff records unknown deployment decisions instead of inventing
them and does not produce Kubernetes YAML.

## Chosen approach

The existing deterministic fact extractor remains the source of observed
facts. It receives small generic additions for Compose networking, environment,
dependencies, and volumes; Dockerfile `EXPOSE`, `ENV`, and `HEALTHCHECK`;
literal endpoint URLs; Python environment reads, filesystem writes, and health
route declarations. Every fact has the existing `kind`, `value`, and `sources`
provenance shape and contains no workload or controller conclusion.

`scripts/handoff_model.py` converts those facts plus separately supplied
workload/controller decisions into `handoff_model_v0_1`. Observed facts remain
in field-level evidence records. Derived controller and relationship entries
include a rationale and supporting evidence. Missing fields use explicit
`unknown` status or an `engineer_input_required` entry.

## Rejected alternatives

- A Kubernetes-manifest generator would require unsupported operational values
  and violate scope.
- A broad AST/call-graph system would exceed the required deterministic,
  high-value evidence.
- Embedding workload/controller decisions in the extractor would blur observed
  and derived layers and regress the existing boundary architecture.

## Boundaries

- No production `SKILL.md` change: repository instructions require an explicit
  request before modifying it.
- No live OpenCode experiment is needed. The frozen real-repository snapshots
  are evaluated deterministically.
- The existing Flower ownership limitation is reported, not specially tuned.

## Tests

Focused unit tests assert literal evidence and field provenance. A deterministic
evaluation writes four example handoffs and assigns manifest-relevant category
coverage as `available`, `partially_available`,
`unavailable_from_repository`, or `extractor_gap`.
