#!/usr/bin/env python3
"""D07: remove only D06's reintroduced analysis-workflow block.

The execution path is D05/D04's unchanged Full Solar Pro 3 PTY trajectory.
This wrapper adds raw-contract and fence-stripped semantic metrics without
changing the production Skill.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import run_ablation as base
import run_d04_serialization_probe as d04
import run_d05_targeted_full_skill_ablation as d05


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_WORKFLOW = """Keep this analysis sequence internal and output-format agnostic:

- survey high-signal evidence; enumerate and accept or reject production process candidates;
- decide independently deployable workload boundaries and classify accepted units by execution type;
- identify relevant runtime relationships and external dependencies; gather evidence required by the active request;
- stop exploring when the required decisions have terminal evidence states.

"""
VALIDATION_REPAIR_POLICY = """- Validate and repair against the active output contract. Run `python scripts/validate_deployment_model.py <output.yaml>` only for the canonical Deployment Model; do not apply its schema or repair loop to a narrower or different contract.
"""
BLOCKS = {
    "analysis-workflow": ANALYSIS_WORKFLOW,
    "validation-repair-policy": VALIDATION_REPAIR_POLICY,
}
FENCE = re.compile(r"\A[ \t]*```(?:yaml|yml)?[ \t]*\r?\n(?P<body>.*?)(?:\r?\n)?[ \t]*```\s*\Z", re.IGNORECASE | re.DOTALL)


def strip_harmless_fence(text: str) -> tuple[str, bool]:
    """Strip exactly one all-document YAML fence; preserve prose/extra text."""
    match = FENCE.fullmatch(text)
    return (match.group("body"), True) if match else (text, False)


def metrics(text: str, completed: bool) -> dict[str, Any]:
    stripped, fence_stripped = strip_harmless_fence(text)
    raw = d04.score_output(text, completed)
    semantic = d04.score_output(stripped, completed)
    return {
        "raw_yaml_parseable": raw["output_parseable"],
        "exact_output_contract_adherence": bool(raw.get("diagnostic_shape_correct", False)),
        "semantic_yaml_parseable_after_fence_stripping": semantic["output_parseable"],
        "semantic_workload_set_correct_after_fence_stripping": semantic["workload_set_correct"],
        "semantic_controller_correct_after_fence_stripping": semantic["controller_correct"],
        "fence_stripped": fence_stripped,
        "timeout_or_noncompletion": not completed,
        "raw_parse_error": raw["parse_error"],
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, int]:
    keys = (
        "raw_yaml_parseable", "exact_output_contract_adherence",
        "semantic_yaml_parseable_after_fence_stripping",
        "semantic_workload_set_correct_after_fence_stripping",
        "semantic_controller_correct_after_fence_stripping",
        "fence_stripped", "timeout_or_noncompletion",
    )
    return {"attempts": len(rows), **{key: sum(bool(row["metrics"][key]) for row in rows) for key in keys}}


def reference_rows(run_root: Path) -> list[dict[str, Any]]:
    rows = []
    for output in sorted(run_root.rglob("model-output.txt")):
        run = json.loads((output.parent / "run.json").read_text(encoding="utf-8"))
        text = output.read_text(encoding="utf-8")
        rows.append({"repeat": run["repeat"], "metrics": metrics(text, bool(run.get("completion_rate_eligible") and run["status"] == "PASS") )})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="D07 residual D06 workflow ablation")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "runs" / "d07-residual-workflow-probe")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--variant", choices=tuple(BLOCKS), default="analysis-workflow")
    args = parser.parse_args()
    # d05.run_one starts from the current production Full Skill.  This is the
    # only extra removal; it will assert the exact block occurs once.
    variant = f"d06-{args.variant}"
    removed_block = BLOCKS[args.variant]
    d05.BLOCKS[variant] = (removed_block,)
    run_root = args.output_dir.resolve() / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results: list[dict[str, Any]] = []
    for repeat in range(1, 4):
        d05.run_one(variant, repeat, run_root, args)
        run_dir = run_root / f"full-minus-{variant}" / d04.FIXTURE / f"repeat-{repeat:02d}"
        metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        metadata["probe"] = "D07-residual-workflow-probe"
        text = (run_dir / "model-output.txt").read_text(encoding="utf-8")
        measured = metrics(text, bool(metadata.get("completion_rate_eligible") and metadata["status"] == "PASS"))
        base.json_write(run_dir / "run.json", metadata)
        score = json.loads((run_dir / "score.json").read_text(encoding="utf-8"))
        score["d07_metrics"] = measured
        base.json_write(run_dir / "score.json", score)
        results.append({"repeat": repeat, "status": metadata["status"], "elapsed_ms": metadata["elapsed_ms"], "metrics": measured})
    d05_reference = ROOT / "artifacts" / "runs" / "d05-targeted-full-skill-output-ablation" / "20260811T223737Z" / "full-minus-workflow-finalization"
    d06_reference = ROOT / "artifacts" / "runs" / "d06-workflow-redesign-d04" / "20260811T224706Z" / "full"
    report = {
        "probe": "D07-residual-workflow-probe", "fixture": d04.FIXTURE,
        "contract": d04.DIAGNOSTIC_CONTRACT, "variant": args.variant, "removed_block": removed_block,
        "references": {
            "d05_workflow_removed": {"path": str(d05_reference), "summary": summarize(reference_rows(d05_reference))},
            "d06_redesigned_full": {"path": str(d06_reference), "summary": summarize(reference_rows(d06_reference))},
        },
        "runs": results, "summary": summarize(results),
    }
    base.json_write(run_root / "run-summary.json", report)
    print(json.dumps({"run_root": str(run_root), "summary": report["summary"], "references": report["references"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
