# Evidence Policy

Use exactly five states:

- `observed`: directly supported by repository evidence
- `inferred`: low-ambiguity conclusion derived from observed evidence
- `unknown`: required evidence was not found within a reasonable scoped search
- `conflicted`: credible evidence disagrees
- `not_applicable`: field does not apply

For `observed` and `inferred`, cite repository-relative evidence. For `inferred`, state the inference rule in `rationale`. For `unknown`, record what evidence is missing. For `conflicted`, preserve the competing evidence instead of choosing silently.

Prefer evidence in this order: executable deployment/container/process config → build/package config → runtime config/entrypoints → targeted source → documentation.
