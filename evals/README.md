# Solar Pro 3 workload-boundary ablation

This suite measures three isolated OpenCode conditions against deterministic,
read-only fixture repositories: `baseline`, `minimal`, and `full`. The seven
fixtures include the required six boundary archetypes and the real integration
fixture `../demo-repositories/jpetstore-6` (override with `JPETSTORE_FIXTURE`).

`full` copies this repository's current `SKILL.md`, `references/`, `assets/`,
and validator without editing them. `minimal` contains only
`minimal-skill/SKILL.md`; its size is measured in each run manifest. `baseline`
installs no Skill and receives only the requested objective.

Run the provider-free smoke suite:

```powershell
python scripts/run_ablation.py --dry-run --output-dir artifacts/runs/smoke
python scripts/score_ablation.py --runs artifacts/runs/smoke
python scripts/summarize_ablation.py --runs artifacts/runs/smoke
```

Run the live Solar Pro 3 experiment (credentials remain in `UPSTAGE_API_KEY`):

```powershell
python scripts/run_ablation.py --repetitions 3 --timeout 300 --output-dir artifacts/runs/live
python scripts/score_ablation.py --runs artifacts/runs/live
python scripts/summarize_ablation.py --runs artifacts/runs/live
```

The discovered runtime identifier is `upstage/solar-pro3`. Live execution uses
the sibling repository's accepted Windows-native pywinpty procedure: it starts
an interactive OpenCode mini session and injects the prompt as stdin. Native
`tmux.exe` is documented there as unable to create panes from this shell, so it
is not presented as a working fallback. Results are always
retained per trajectory under `artifacts/runs/<run-id>/<condition>/<fixture>/`.
`UNAVAILABLE` is recorded, rather than fabricated, when OpenCode or provider
credentials are unavailable. Scope and retrieval are secondary experiments:

```powershell
python scripts/run_ablation.py --dry-run --scope-test
python scripts/run_ablation.py --retrieval-test --repetitions 3
```
