---
name: k8s-workload-boundaries-minimal
description: Identify Kubernetes workload boundaries from repository evidence.
---

# Kubernetes workload boundaries

- A workload needs a distinct production start definition.
- Separate processes only with evidence of independent lifecycle (deploy, start, stop, restart, or scale).
- Directory, module/package, port, dependency, database use, and filesystem writes alone are not workload boundaries.
- Database use or filesystem writes alone do not require a StatefulSet.
- A helper is not a sidecar without lifecycle-coupling/co-scheduling evidence.
- One accepted production process is one workload unit.
- External dependencies are not application workloads.
