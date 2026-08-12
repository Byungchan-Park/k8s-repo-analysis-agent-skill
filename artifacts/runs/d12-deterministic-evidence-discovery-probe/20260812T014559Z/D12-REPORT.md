# D12 — Deterministic Evidence Discovery Probe

## Result

`DISCOVERY_NOT_SUFFICIENT`

Deterministic discovery made Solar's repository access materially narrower and
more successful, but it did not recover D10 fixed-evidence reliability under
the required tiny D04 contract. Neither inventory arm produced a controller-
correct, exact-contract, completed result in all three runs.

## Preconditions

The condition-specific harness preflight passed for all A/B/C conditions before
any scored trajectory started. It verified fixture integrity, isolated runtime
setup, OpenCode readiness, a terminal response, and the Minimal Boundary
Skill's installed/readable `SKILL.md` for C.

## Deterministic inventory

The inventory was generated using generic path and filename role rules only:

- root build manifests;
- root runtime documentation;
- application bootstrap filenames.

It did not inspect contents or infer a workload, controller, or boundary. The
resulting candidates are recorded in `evidence-inventory.json`.

## Aggregate measurements

| Condition | Workload correct | Controller correct | Exact contract | Completed | Inventory files selected/read | Failed reads | Tool calls | Stable |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| A — open exploration | 0/3 | 0/3 | 1/3 | 2/3 | 0 | 1 | 158 | no |
| B — deterministic inventory | 1/3 | 0/3 | 1/3 | 3/3 | 6 | 0 | 6 | no |
| C — inventory + Minimal Boundary rules | 2/3 | 0/3 | 2/3 | 3/3 | 8 | 0 | 9 | no |

Unnecessary repository reads were zero in B and C. C's trace also includes
one support read of its isolated Skill file; it is not a target-repository
exploration read. Tool-call counts are terminal-observed counts; the open
exploration timeout trace retained many repeated tool events.

## Interpretation

The generic inventory surfaced the same three high-signal file roles needed
for this small fixture without hardcoding fixture-specific paths. B and C
therefore avoided failed repository reads and used far fewer observed tools
than A. However, Solar still returned `unknown` controller values or violated
the exact YAML contract, so the primary reliability criterion was not met.

No JPetStore trajectory or full matrix was run. The production Skill was not
modified.
