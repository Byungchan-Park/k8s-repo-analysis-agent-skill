# Repository Instructions

## Review and planning records

Store design reviews, ticket backlogs, specifications, and implementation plans
under `docs/superpowers/`. Keep review-only material under
`docs/superpowers/reviews/`; promote approved implementation work into the
existing `specs/` and `plans/` directories.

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

### OpenCode host execution on Windows

Launch live OpenCode preflights and scored runs in host execution, outside the
managed command sandbox. In the sandbox, Bun/OpenCode can fail before input
readiness because its startup project-status probe cannot spawn `git`
(`EPERM: operation not permitted, uv_spawn 'git'`). Record that condition as a
`HARNESS_FAILURE`; do not treat it as a model result or try to repair it by
increasing a timeout.

Starting `tmux` from inside the managed sandbox does not bypass this limit: its
children inherit the same restriction. A separately host-allocated tmux session
is acceptable for log retention or recovery, but only when OpenCode itself runs
outside the managed sandbox. Preserve the existing isolated runtime, terminal
dimensions, prompts, and evaluation semantics.

After an experiment is complete, verify the relevant results and commit the
experiment runner, frozen reports, and other task-related changes before
handing off. Do not commit unrelated workspace changes.
