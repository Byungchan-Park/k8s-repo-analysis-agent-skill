# Workload Boundary Decision

Use this reference only for deciding how accepted production processes group into independently operated Kubernetes workload units.

## Decision rule

For multiple processes, a split is justified when both conditions hold:

1. **Distinct production start definitions** exist for the proposed units.
2. **Independent lifecycle evidence** shows they can be operated separately (deploy/start/stop/restart/scale).

Directory, package, port, dependency, Secret, resource, network, or state differences alone do not establish a boundary.

## Evidence strength

Strong signals include separate production entrypoints plus separate container/service definitions, deployment/restart/scale operations, or equivalent executable operational configuration.

Documentation can corroborate lifecycle intent but should not override contradictory executable configuration.

## Single-process case

One accepted production process deterministically forms one workload unit. Do not search for pairwise lifecycle evidence.

## Same-Pod multi-container case

Group a helper with a primary container only when evidence supports intrinsic lifecycle coupling and co-scheduling/co-termination. Otherwise keep placement unresolved; do not invent a sidecar.

## Independence of decisions

Boundary grouping does not decide controller type or persistence semantics. Decide those separately.
