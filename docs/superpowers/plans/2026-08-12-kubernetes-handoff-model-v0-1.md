# Kubernetes Deployment Handoff Model v0.1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an evidence-grounded Kubernetes deployment handoff IR and evaluate it against the four frozen real repositories.

**Architecture:** Extend the existing evidence-only extractor with generic literal facts, then map these facts and externally supplied workload decisions into a normalized handoff. A deterministic evaluator emits examples and a coverage assessment; it neither runs OpenCode nor creates manifests.

**Tech Stack:** Python standard library, PyYAML, existing D15/D21 evidence extractor and snapshots.

## Global Constraints

- Preserve observed, derived, and unresolved layers.
- Retain repository-relative evidence provenance for material fields.
- Do not generate Kubernetes YAML or fabricate deployment values.
- Do not add repository-specific or framework-to-controller shortcuts.
- Do not modify `SKILL.md` without explicit authorization.

---

### Task 1: Evidence extraction tests and extensions

**Files:**
- Modify: `scripts/test_d19_process_evidence_extractor.py`
- Modify: `scripts/run_d15_spring_petclinic_probe.py`

**Interfaces:**
- Produces observed fact kinds: `compose_network_binding`, `compose_environment`,
  `compose_dependency`, `compose_volume_mount`, `dockerfile_exposed_port`,
  `dockerfile_environment`, `dockerfile_healthcheck`, `environment_read`,
  `endpoint_reference`, `filesystem_write`, and `health_route`.

- [ ] **Step 1: Write failing tests** for the repository-02 Compose database URL,
  inbound ports, volume mount, and repository-04 Redis endpoint.
- [ ] **Step 2: Run** `python scripts/test_d19_process_evidence_extractor.py`
  and confirm the new assertions fail because those facts do not exist.
- [ ] **Step 3: Implement minimal literal extraction** with source provenance and
  redacted secret-bearing URL credentials.
- [ ] **Step 4: Run** `python scripts/test_d19_process_evidence_extractor.py`
  and confirm it passes.

### Task 2: Handoff builder tests and implementation

**Files:**
- Create: `scripts/test_handoff_model.py`
- Create: `scripts/handoff_model.py`

**Interfaces:**
- `build_handoff(repository: str, facts: list[dict], workload_decisions: list[dict]) -> dict`
- Each decision has `id`, `identity`, `controller`, and supporting fact selectors.

- [ ] **Step 1: Write failing tests** for derived controller provenance,
  structured Redis relationship, explicit runtime unknowns, and unresolved
  engineering input.
- [ ] **Step 2: Run** `python scripts/test_handoff_model.py` and confirm import
  failure because the builder does not exist.
- [ ] **Step 3: Implement the smallest normalized builder** using evidence
  references and explicit unknown states.
- [ ] **Step 4: Run** `python scripts/test_handoff_model.py` and confirm it
  passes.

### Task 3: Frozen-repository evaluation and report

**Files:**
- Create: `scripts/run_handoff_model_v01_evaluation.py`
- Create: `docs/HANDOFF-MODEL-V0.1-REPORT.md`

**Interfaces:**
- Evaluation writes example JSON handoffs and `sufficiency.json` below
  `artifacts/runs/handoff-model-v0.1/<timestamp>/`.

- [ ] **Step 1: Write a failing evaluation test** that requires all four
  repositories and every coverage category.
- [ ] **Step 2: Run** the focused test and confirm failure before evaluator
  implementation.
- [ ] **Step 3: Implement evaluation** over frozen snapshots and write the
  durable report with schema, evidence mapping, gap analysis, examples,
  sufficiency matrix, regressions, limitations, and next capability.
- [ ] **Step 4: Run focused and existing topology regression checks**, inspect
  generated examples, then commit only task-related files.
