# Repository Instructions

## Live ablation and evaluation runs

Before creating, changing, or executing a live repeated ablation/evaluation
runner, read [EXPERIMENT-PROTOCOL.md](EXPERIMENT-PROTOCOL.md) and the most
recent relevant `preflight-summary.json` and experiment report under
`artifacts/runs/`.

Every condition must pass a condition-specific harness preflight before any
scored repetition starts. The preflight must verify isolated runtime setup,
fixture integrity, OpenCode input readiness, a terminal response, and—for a
Skill condition—that the installed `SKILL.md` is present and readable.

If a preflight fails:

- record it as `HARNESS_FAILURE`;
- do not include it in model-performance denominators;
- do not start or aggregate the repeated experiment matrix;
- fix the harness and run a fresh preflight first.

Use short disposable runtime paths on Windows (for example `artifacts/d11rt`)
when copying Skills. Keep per-run trace directories for evidence only. Do not
modify the production Skill unless the user explicitly requests that change.

After an experiment is complete, verify the relevant results and commit the
experiment runner, frozen reports, and other task-related changes before
handing off. Do not commit unrelated workspace changes.
