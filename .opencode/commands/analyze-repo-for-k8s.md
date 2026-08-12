---
description: Analyze repository or @path for Kubernetes Deployment Model
---

Load and follow the `analyze-repo-for-k8s-deployment-model` Skill.

Requested scope: $ARGUMENTS

- No argument: analyze the current repository/worktree.
- `@path`: use it as primary analysis scope and output boundary.
- Read root/parent context only when required for the requested scope's build, start, boundary, runtime, or deployment decisions.
- Do not emit unrelated outside-scope workloads.
- If the requested scope is not independently deployable, emit no fabricated workload and record `not_independently_deployable`.
- Invalid scope must fail without whole-repository fallback.
- Keep the target repository read-only.
- Return canonical Deployment Model YAML.
