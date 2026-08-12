# Solar Pro 3 full-Skill ablation decision

Current decision: `INCONCLUSIVE`.

The provider-free suite passed, but it only verifies harness and scoring
mechanics. It cannot establish model-quality differences. The first real
Solar Pro 3/OpenCode JPetStore 6 baseline trajectory used the Windows-native
interactive PTY procedure, ran for the required 300 seconds, read repository
files, preserved the target unchanged, and timed out before a final Deployment
Model. It is retained under `artifacts/runs/live-jpetstore-probe/` as `FAIL`,
not scored as a successful model result.

Therefore there is not yet a complete three-condition, three-repetition
comparison from which to justify the complexity of the current full Skill.
No v0.4 recommendation is made from this incomplete evidence.
